"""Style-template analysis API (uploads / allowlisted URLs -> rea-video decompose).

Only ``rea-video decompose`` is ever executed. No plan/remake subcommand is
invoked and no generation is started. Results are persisted as a template,
version, analysis, shots and explicit unknowns.
"""
from __future__ import annotations

import logging
import threading
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import SessionLocal, get_db
from ..deps import current_user
from ..models import (
    StyleAnalysis,
    StyleShot,
    StyleTemplate,
    StyleTemplateVersion,
    StyleUnknown,
    User,
    utcnow,
)
from ..services import analysis as analysis_service
from ..services.analysis import (
    AnalysisError,
    AnalysisOptions,
    Source,
    analyze_file,
    check_rea_video,
    prepare_source,
    probe_media,
    work_root,
)

log = logging.getLogger("studio.style_templates")

router = APIRouter(prefix="/api", tags=["style-templates"])

_OPTION_FIELDS = (
    "vlm",
    "ocr_lang",
    "stems",
    "asr",
    "timeout_seconds",
    "workers",
    "cleanup",
    "keep_failed",
    "name",
    "project_id",
    "create_template",
)


def _options_from_row(row: StyleAnalysis) -> AnalysisOptions:
    raw = row.options or {}
    kwargs: dict[str, Any] = {name: raw.get(name) for name in _OPTION_FIELDS if raw.get(name) is not None}
    kwargs.setdefault("vlm", False)
    kwargs.setdefault("ocr_lang", "en")
    kwargs.setdefault("stems", False)
    kwargs.setdefault("asr", False)
    kwargs.setdefault("timeout_seconds", analysis_service.analysis_timeout_seconds())
    kwargs.setdefault("workers", 4)
    kwargs.setdefault("cleanup", True)
    kwargs.setdefault("keep_failed", False)
    kwargs.setdefault("create_template", True)
    return AnalysisOptions(**kwargs)


def _source_from_row(row: StyleAnalysis) -> Source:
    meta = probe_media(row.storage_path) if row.storage_path else {}
    return Source(
        path=Path(row.storage_path or ""),
        filename=row.source_filename or "source.mp4",
        kind=row.source_kind or "upload",
        url=row.source_url,
        sha256=row.sha256 or "",
        size_bytes=int(row.size_bytes or meta.get("size_bytes") or 0),
        duration_seconds=float(row.duration_seconds or meta.get("duration_seconds") or 0),
        width=row.width or meta.get("width"),
        height=row.height or meta.get("height"),
        fps=row.fps or meta.get("fps"),
        has_audio=bool(meta.get("has_audio")),
        vcodec=meta.get("vcodec"),
        acodec=meta.get("acodec"),
        metadata=meta,
    )


def _cleanup_workdir(workdir: Path, source_path: Path | None) -> None:
    """Keep the source and rea-video's breakdown.json; drop frames/stems/intermediates."""
    if not workdir.exists():
        return
    keep_files = {source_path.name} if source_path else set()
    for child in workdir.iterdir():
        if child.is_dir():
            if child.name == "rea-output":
                for sub in child.iterdir():
                    if sub.name == "breakdown.json":
                        continue
                    if sub.is_dir():
                        import shutil

                        shutil.rmtree(sub, ignore_errors=True)
                    else:
                        sub.unlink(missing_ok=True)
            else:
                import shutil

                shutil.rmtree(child, ignore_errors=True)
        elif child.name not in keep_files:
            child.unlink(missing_ok=True)


def _template_access(db: Session, template: StyleTemplate, user: User) -> None:
    if template.org_id != user.org_id:
        raise HTTPException(status_code=404, detail={"code": "template_not_found"})
    if template.project_id:
        from ..deps import require_project_role

        try:
            require_project_role(db, user, template.project_id, "viewer")
        except LookupError:
            raise HTTPException(status_code=404, detail={"code": "template_not_found"}) from None
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"}) from None


def _get_template(db: Session, template_id: str, user: User) -> StyleTemplate:
    try:
        template = db.get(StyleTemplate, uuid.UUID(template_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail={"code": "template_not_found"}) from None
    if template is None:
        raise HTTPException(status_code=404, detail={"code": "template_not_found"})
    _template_access(db, template, user)
    return template


def _get_analysis(db: Session, analysis_id: str, user: User) -> StyleAnalysis:
    try:
        row = db.get(StyleAnalysis, uuid.UUID(analysis_id))
    except (ValueError, AttributeError):
        raise HTTPException(status_code=404, detail={"code": "analysis_not_found"}) from None
    if row is None or row.org_id != user.org_id:
        raise HTTPException(status_code=404, detail={"code": "analysis_not_found"})
    if row.project_id:
        from ..deps import require_project_role

        try:
            require_project_role(db, user, row.project_id, "viewer")
        except LookupError:
            raise HTTPException(status_code=404, detail={"code": "analysis_not_found"}) from None
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"}) from None
    return row


def _analysis_out(row: StyleAnalysis) -> dict[str, Any]:
    result = row.result or {}
    return {
        "id": str(row.id),
        "status": row.status,
        "engine": row.engine,
        "engine_version": row.engine_version,
        "error_code": row.error_code,
        "error_message": row.error_message,
        "degraded": bool((result.get("summary") or {}).get("degraded")) if result else None,
        "source": {
            "kind": row.source_kind,
            "filename": row.source_filename,
            "url": row.source_url,
            "sha256": row.sha256,
            "size_bytes": row.size_bytes,
            "duration_seconds": row.duration_seconds,
            "width": row.width,
            "height": row.height,
            "fps": row.fps,
        },
        "template_id": str(row.template_id) if row.template_id else None,
        "template_version_id": str(row.template_version_id) if row.template_version_id else None,
        "summary": result.get("summary"),
        "diagnostics": row.diagnostics or {},
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
    }


def _execute_analysis(analysis_id: str) -> None:
    """Worker: run analysis, persist template/version/shots/unknowns, or record the failure."""
    db = SessionLocal()
    try:
        row = db.get(StyleAnalysis, uuid.UUID(analysis_id))
        if row is None:
            return
        row.status = "running"
        row.started_at = utcnow()
        row.error_code = None
        row.error_message = None
        db.commit()

        options = _options_from_row(row)
        if not row.storage_path:
            raise AnalysisError("source_unavailable", "analysis has no stored source file", 422)
        source = _source_from_row(row)
        workdir = Path(row.storage_path).parent
        result = analyze_file(source, options, workdir, name=options.name)
        spec = result["spec"]

        version: StyleTemplateVersion | None = None
        template: StyleTemplate | None = None
        if options.create_template:
            template = StyleTemplate(
                org_id=row.org_id,
                project_id=row.project_id,
                name=spec["name"],
                description=f"Style template derived from rea-video analysis {row.id}",
                kind="video",
                status="draft",
                current_version=spec["version"],
                source_sha256=row.sha256,
                source_filename=row.source_filename,
                source_url=row.source_url,
                source_duration_seconds=row.duration_seconds,
                source_width=row.width,
                source_height=row.height,
                created_by=row.created_by,
            )
            db.add(template)
            db.flush()
            version = StyleTemplateVersion(
                template_id=template.id,
                version=spec["version"],
                spec=spec,
                status="active",
                analysis_id=row.id,
                created_by=row.created_by,
            )
            db.add(version)
            db.flush()
            row.template_id = template.id
            row.template_version_id = version.id
            template.current_version = spec["version"]

        for shot in spec["shots"]:
            db.add(
                StyleShot(
                    analysis_id=row.id,
                    template_id=template.id if template else None,
                    template_version_id=version.id if version else None,
                    index=int(shot["index"]),
                    label=shot.get("label"),
                    method=shot.get("method"),
                    confidence=shot.get("confidence"),
                    start_seconds=shot.get("start"),
                    end_seconds=shot.get("end"),
                    duration_seconds=shot.get("duration"),
                    settings=shot.get("settings") or {},
                    captions=shot.get("captions") or [],
                    prompts=shot.get("prompts") or {},
                    required_inputs=shot.get("required_inputs") or [],
                    constraints=shot.get("constraints") or [],
                    unknowns=shot.get("unknowns") or [],
                )
            )
        for unknown in spec["unknowns"]:
            db.add(
                StyleUnknown(
                    analysis_id=row.id,
                    template_id=template.id if template else None,
                    template_version_id=version.id if version else None,
                    code=unknown["code"],
                    category=unknown.get("category") or "other",
                    severity=unknown.get("severity") or "medium",
                    question=unknown.get("question") or "",
                    evidence=unknown.get("evidence") or {},
                    status="open",
                )
            )

        row.engine_version = spec["analysis"].get("engine_version")
        row.result = spec
        row.diagnostics = {
            **(row.diagnostics or {}),
            **result["diagnostics"],
            "models": result["diagnostics"].get("models") or (row.diagnostics or {}).get("models"),
        }
        row.status = "succeeded"
        row.finished_at = utcnow()
        db.commit()
        if options.cleanup:
            _cleanup_workdir(workdir, Path(row.storage_path))
        log.info("style analysis %s succeeded (%d shots, %d unknowns)", row.id, len(spec["shots"]), len(spec["unknowns"]))
    except AnalysisError as exc:
        db.rollback()
        row = db.get(StyleAnalysis, uuid.UUID(analysis_id))
        if row is not None:
            row.status = "unavailable" if exc.status_code == 503 else "failed"
            row.error_code = exc.code
            row.error_message = exc.message
            row.finished_at = utcnow()
            row.diagnostics = {**(row.diagnostics or {}), "error": {"code": exc.code, "message": exc.message}}
            db.commit()
            log.warning("style analysis %s %s: %s", analysis_id, row.status, exc.message)
    except Exception:  # noqa: BLE001 - never leave a job queued
        log.exception("style analysis %s failed unexpectedly", analysis_id)
        db.rollback()
        row = db.get(StyleAnalysis, uuid.UUID(analysis_id))
        if row is not None:
            row.status = "failed"
            row.error_code = "internal_error"
            row.error_message = "Unexpected analysis error; see server logs"
            row.finished_at = utcnow()
            row.diagnostics = {**(row.diagnostics or {}), "error": {"code": "internal_error"}}
            db.commit()
    finally:
        db.close()


def _start_analysis(analysis_id: str) -> None:
    threading.Thread(target=_execute_analysis, args=(analysis_id,), daemon=True).start()


@router.post("/style-templates/analyses", status_code=202)
async def create_analysis(
    file: UploadFile | None = File(None),
    url: str | None = Form(None),
    name: str | None = Form(None),
    project_id: str | None = Form(None),
    create_template: bool = Form(True),
    vlm: bool = Form(False),
    ocr_lang: str = Form("en"),
    stems: bool = Form(False),
    asr: bool = Form(False),
    timeout_seconds: int = Form(900),
    workers: int = Form(4),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    """Accept an upload or allowlisted URL and start a rea-video decompose job."""
    if bool(file) == bool(url):
        raise HTTPException(
            status_code=422,
            detail={"code": "source_required", "message": "provide exactly one of 'file' or 'url'"},
        )
    if ocr_lang not in {"zh", "en", "ja", "ko"}:
        raise HTTPException(status_code=422, detail={"code": "invalid_ocr_lang", "allowed": ["zh", "en", "ja", "ko"]})
    if timeout_seconds < 30 or timeout_seconds > 3600:
        raise HTTPException(status_code=422, detail={"code": "invalid_timeout", "min": 30, "max": 3600})
    if workers < 1 or workers > 16:
        raise HTTPException(status_code=422, detail={"code": "invalid_workers", "min": 1, "max": 16})
    project_uuid = None
    if project_id:
        from ..deps import require_project_role

        try:
            project_uuid = uuid.UUID(project_id)
        except ValueError:
            raise HTTPException(status_code=422, detail={"code": "invalid_project_id"}) from None
        try:
            require_project_role(db, user, project_uuid, "viewer")
        except LookupError:
            raise HTTPException(status_code=404, detail={"code": "project_not_found"}) from None
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"}) from None

    try:
        preflight = check_rea_video()
    except AnalysisError as exc:
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from None

    analysis_id = uuid.uuid4()
    workdir = work_root() / str(analysis_id)
    workdir.mkdir(parents=True, exist_ok=True)
    try:
        data: bytes | None = None
        filename = "source.mp4"
        source: Source | None = None
        if file is not None:
            filename = analysis_service._safe_filename(file.filename or "source.mp4")
            chunks: list[bytes] = []
            total = 0
            while chunk := await file.read(1024 * 1024):
                total += len(chunk)
                if total > analysis_service.max_upload_bytes():
                    raise HTTPException(
                        status_code=413,
                        detail={"code": "file_too_large", "limit_bytes": analysis_service.max_upload_bytes()},
                    )
                chunks.append(chunk)
            data = b"".join(chunks)
            suffix = Path(filename).suffix.lower() or ".mp4"
            source_path = workdir / f"source{suffix}"
            source_path.write_bytes(data)
            source = prepare_source(file_path=str(source_path), dest_dir=workdir)
            source = replace(source, filename=filename)
        else:
            source = prepare_source(url=url, dest_dir=workdir)
        if source is None:
            raise HTTPException(status_code=422, detail={"code": "source_required"})
        options = AnalysisOptions(
            vlm=bool(vlm),
            ocr_lang=ocr_lang,
            stems=bool(stems),
            asr=bool(asr),
            timeout_seconds=int(timeout_seconds),
            workers=int(workers),
            cleanup=True,
            keep_failed=False,
            name=name,
            project_id=project_id,
            create_template=bool(create_template),
        )
        row = StyleAnalysis(
            id=analysis_id,
            org_id=user.org_id,
            project_id=project_uuid,
            source_kind="upload" if file is not None else "url",
            source_filename=source.filename,
            source_url=source.url,
            storage_path=str(source.path),
            sha256=source.sha256,
            size_bytes=source.size_bytes,
            duration_seconds=source.duration_seconds,
            width=source.width,
            height=source.height,
            fps=source.fps,
            engine="rea-video",
            status="queued",
            options={
                "vlm": options.vlm,
                "ocr_lang": options.ocr_lang,
                "stems": options.stems,
                "asr": options.asr,
                "timeout_seconds": options.timeout_seconds,
                "workers": options.workers,
                "cleanup": options.cleanup,
                "keep_failed": options.keep_failed,
                "name": name,
                "project_id": project_id,
                "create_template": options.create_template,
            },
            diagnostics={"preflight": preflight, "engine": "rea-video"},
            created_by=user.id,
        )
        db.add(row)
        db.commit()
    except AnalysisError as exc:
        import shutil

        shutil.rmtree(workdir, ignore_errors=True)
        raise HTTPException(status_code=exc.status_code, detail={"code": exc.code, "message": exc.message}) from None
    except HTTPException:
        import shutil

        shutil.rmtree(workdir, ignore_errors=True)
        raise
    except Exception as exc:  # noqa: BLE001
        import shutil

        shutil.rmtree(workdir, ignore_errors=True)
        log.exception("failed to queue style analysis")
        raise HTTPException(status_code=500, detail={"code": "queue_failed", "message": str(exc)}) from None

    _start_analysis(str(analysis_id))
    return {"id": str(analysis_id), "status": "queued", "status_url": f"/api/style-templates/analyses/{analysis_id}"}


@router.get("/style-templates/analyses")
def list_analyses(
    project_id: str | None = Query(None),
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(StyleAnalysis).where(StyleAnalysis.org_id == user.org_id)
    if project_id:
        stmt = stmt.where(StyleAnalysis.project_id == uuid.UUID(project_id))
    if status:
        stmt = stmt.where(StyleAnalysis.status == status)
    rows = db.scalars(stmt.order_by(StyleAnalysis.created_at.desc()).limit(limit)).all()
    return {"items": [_analysis_out(row) for row in rows], "count": len(rows)}


@router.get("/style-templates/analyses/{analysis_id}")
def get_analysis(analysis_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    return _analysis_out(_get_analysis(db, analysis_id, user))


@router.get("/style-templates/analyses/{analysis_id}/spec")
def get_analysis_spec(analysis_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    row = _get_analysis(db, analysis_id, user)
    if row.status != "succeeded" or not row.result:
        raise HTTPException(
            status_code=409,
            detail={"code": "analysis_not_ready", "status": row.status, "error_code": row.error_code},
        )
    return {"analysis_id": str(row.id), "template_id": str(row.template_id) if row.template_id else None, "spec": row.result}


@router.get("/style-templates")
def list_templates(
    project_id: str | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(StyleTemplate).where(StyleTemplate.org_id == user.org_id)
    if project_id:
        stmt = stmt.where(StyleTemplate.project_id == uuid.UUID(project_id))
    if status:
        stmt = stmt.where(StyleTemplate.status == status)
    if q:
        stmt = stmt.where(StyleTemplate.name.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(StyleTemplate.created_at.desc()).limit(limit)).all()
    items = []
    for template in rows:
        if template.project_id:
            from ..deps import require_project_role

            try:
                require_project_role(db, user, str(template.project_id), "viewer")
            except (LookupError, PermissionError):
                continue
        version = db.scalar(
            select(StyleTemplateVersion)
            .where(StyleTemplateVersion.template_id == template.id)
            .order_by(StyleTemplateVersion.created_at.desc())
            .limit(1)
        )
        items.append(
            {
                "id": str(template.id),
                "name": template.name,
                "description": template.description,
                "kind": template.kind,
                "status": template.status,
                "current_version": template.current_version,
                "project_id": str(template.project_id) if template.project_id else None,
                "version_id": str(version.id) if version else None,
                "created_at": template.created_at.isoformat() if template.created_at else None,
            }
        )
    return {"items": items, "count": len(items)}


@router.get("/style-templates/{template_id}")
def get_template(template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    template = _get_template(db, template_id, user)
    version = db.scalar(
        select(StyleTemplateVersion)
        .where(StyleTemplateVersion.template_id == template.id)
        .order_by(StyleTemplateVersion.created_at.desc())
        .limit(1)
    )
    shots = db.scalars(select(StyleShot).where(StyleShot.template_id == template.id)).all()
    unknowns = db.scalars(select(StyleUnknown).where(StyleUnknown.template_id == template.id)).all()
    return {
        "template": {
            "id": str(template.id),
            "name": template.name,
            "description": template.description,
            "kind": template.kind,
            "status": template.status,
            "current_version": template.current_version,
            "project_id": str(template.project_id) if template.project_id else None,
            "source_sha256": template.source_sha256,
            "source_filename": template.source_filename,
            "created_at": template.created_at.isoformat() if template.created_at else None,
        },
        "version": {
            "id": str(version.id) if version else None,
            "version": version.version if version else None,
            "status": version.status if version else None,
            "created_at": version.created_at.isoformat() if version and version.created_at else None,
        },
        "spec": version.spec if version else None,
        "shot_count": len(shots),
        "unknown_count": len(unknowns),
    }


@router.get("/style-templates/{template_id}/versions")
def list_template_versions(template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    template = _get_template(db, template_id, user)
    rows = db.scalars(
        select(StyleTemplateVersion)
        .where(StyleTemplateVersion.template_id == template.id)
        .order_by(StyleTemplateVersion.created_at.desc())
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "version": row.version,
                "status": row.status,
                "analysis_id": str(row.analysis_id) if row.analysis_id else None,
                "created_at": row.created_at.isoformat() if row.created_at else None,
                "spec": row.spec,
            }
            for row in rows
        ]
    }


@router.get("/style-templates/{template_id}/spec")
def get_template_spec(template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    template = _get_template(db, template_id, user)
    version = db.scalar(
        select(StyleTemplateVersion)
        .where(StyleTemplateVersion.template_id == template.id)
        .order_by(StyleTemplateVersion.created_at.desc())
        .limit(1)
    )
    if version is None:
        raise HTTPException(status_code=404, detail={"code": "version_not_found"})
    return {"template_id": str(template.id), "version": version.version, "spec": version.spec}


@router.get("/style-templates/{template_id}/shots")
def list_template_shots(template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    template = _get_template(db, template_id, user)
    rows = db.scalars(
        select(StyleShot)
        .where(StyleShot.template_id == template.id)
        .order_by(StyleShot.index)
    ).all()
    return {
        "items": [
            {
                "index": row.index,
                "id": str(row.id),
                "label": row.label,
                "method": row.method,
                "confidence": row.confidence,
                "start_seconds": row.start_seconds,
                "end_seconds": row.end_seconds,
                "duration_seconds": row.duration_seconds,
                "settings": row.settings,
                "captions": row.captions,
                "prompts": row.prompts,
                "required_inputs": row.required_inputs,
                "constraints": row.constraints,
                "unknowns": row.unknowns,
            }
            for row in rows
        ]
    }


@router.get("/style-templates/{template_id}/unknowns")
def list_template_unknowns(template_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    template = _get_template(db, template_id, user)
    rows = db.scalars(
        select(StyleUnknown)
        .where(StyleUnknown.template_id == template.id)
        .order_by(StyleUnknown.created_at)
    ).all()
    return {
        "items": [
            {
                "id": str(row.id),
                "code": row.code,
                "category": row.category,
                "severity": row.severity,
                "question": row.question,
                "evidence": row.evidence,
                "status": row.status,
            }
            for row in rows
        ]
    }