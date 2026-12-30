from __future__ import annotations

import json
import logging
import os
import shutil
import urllib.request
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from ..deps import audit, current_user
from ..models import CostEvent, ContentItem, ProjectMember, RenderJob, TestRun, User, VideoVersion
from ..services import test_studio
from ..services.integrations import RENDERER_URL, _renderer_token
from ..db import get_db

router = APIRouter(prefix="/api/test-studio", tags=["test-studio"])
logger = logging.getLogger(__name__)


def _project(db: Session, user: User, project_id: str, min_role: str = "editor"):
    from ..deps import require_project_role

    try:
        project, membership = require_project_role(db, user, project_id, min_role)
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return project, membership


def _run_or_404(db: Session, run_id: str) -> TestRun:
    try:
        run = db.get(TestRun, uuid.UUID(run_id))
    except (ValueError, TypeError):
        run = None
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "test_run_not_found"})
    return run


@router.get("/catalog")
def catalog(user: User = Depends(current_user), db: Session = Depends(get_db)):
    return {
        "formats": test_studio.FORMATS,
        "media_providers": test_studio.MEDIA_PROVIDERS,
        "voice_catalog": test_studio.VOICE_CATALOG,
        "renderers": test_studio.RENDERERS,
        "video_presets": test_studio.VIDEO_PRESETS,
    }


@router.get("/projects/{project_id}/defaults")
def defaults(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _project(db, user, project_id, "viewer")
    try:
        return test_studio.project_defaults(db, uuid.UUID(project_id))
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})


@router.post("/runs", status_code=201)
def create_run(body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project_id = str(body.get("project_id") or "")
    if not project_id:
        raise HTTPException(status_code=400, detail={"code": "project_id_required"})
    _project(db, user, project_id, "editor")
    try:
        run = test_studio._build_run(db, uuid.UUID(project_id), user, body)
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    audit(db, user, "test_studio.run_create", "test_run", str(run.id), project_id,
          {"mode": run.mode, "execution_mode": run.execution_mode}, request)
    db.commit()
    return test_studio.run_detail(db, run)


@router.get("/projects/{project_id}/configuration")
def configuration(project_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _project(db, user, project_id, "viewer")
    try:
        return test_studio._defaults_config(db, uuid.UUID(project_id))
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})


@router.post("/projects/{project_id}/ideas")
def project_ideas(project_id: str, body: dict[str, Any] | None = None, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Generate idea candidates in an isolated dry run (never a production run)."""
    _project(db, user, project_id, "editor")
    body = body or {}
    try:
        run = test_studio._build_run(db, uuid.UUID(project_id), user, {
            "mode": "content", "execution_mode": "dry_run", "name": "Idea generation",
            "configuration": {"content": {"generate_idea": True, "idea_mode": "ai", "topic": body.get("topic") or ""}},
        })
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    result = test_studio.execute_run(db, run, full=False)
    ideas: list[Any] = []
    for step in result.get("steps") or []:
        out = step.get("output") or {}
        if isinstance(out.get("ideas"), list):
            ideas = out["ideas"]
            break
    return {"ideas": ideas, "run_id": str(run.id), "status": result.get("status"), "steps": result.get("steps")}


@router.get("/runs")
def list_runs(
    project_id: str | None = Query(None),
    status: str | None = Query(None),
    limit: int = Query(50, ge=1, le=200),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(TestRun).order_by(TestRun.created_at.desc()).limit(min(limit, 200))
    if project_id:
        _project(db, user, project_id, "viewer")
        stmt = stmt.where(TestRun.project_id == uuid.UUID(project_id))
    elif user.global_role not in ("owner", "admin"):
        from ..models import ProjectMember

        member_ids = db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all()
        stmt = stmt.where(TestRun.project_id.in_(member_ids))
    if status:
        stmt = stmt.where(TestRun.status == status)
    runs = list(db.scalars(stmt).all())
    return {"items": [test_studio.run_detail(db, r) for r in runs]}


@router.get("/runs/{run_id}")
def get_run(run_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_or_404(db, run_id)
    _project(db, user, str(run.project_id), "viewer")
    return test_studio.run_detail(db, run)


@router.delete("/runs/{run_id}")
def delete_run(run_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_or_404(db, run_id)
    _project(db, user, str(run.project_id), "editor")
    if run.status == "running":
        raise HTTPException(status_code=409, detail={"code": "run_active", "message": "Cancel the run before deleting it."})
    job = db.get(RenderJob, run.render_job_id) if run.render_job_id else None
    if job and job.status in ("queued", "running"):
        raise HTTPException(status_code=409, detail={"code": "run_active", "message": "Cancel the run before deleting it."})
    content = db.get(ContentItem, run.content_id) if run.content_id else None
    video = db.get(VideoVersion, run.video_version_id) if run.video_version_id else None
    content_id = str(run.content_id) if run.content_id else None
    video_id = str(run.video_version_id) if run.video_version_id else None
    if content:
        other = db.scalar(select(func.count()).select_from(TestRun).where(TestRun.content_id == content.id, TestRun.id != run.id)) or 0
        if other:
            raise HTTPException(status_code=409, detail={"code": "content_in_use", "message": "This content is used by another test run."})
    if video:
        other_video = db.scalar(select(func.count()).select_from(TestRun).where(TestRun.video_version_id == video.id, TestRun.id != run.id)) or 0
        if other_video:
            raise HTTPException(status_code=409, detail={"code": "video_in_use", "message": "This video is used by another test run."})
    paths: list[str] = []
    if video:
        paths.append(video.storage_path)
    if job and job.output_path:
        paths.append(job.output_path)
    db.query(CostEvent).filter(CostEvent.test_run_id == run.id).delete()
    video_ids: set = set()
    if content:
        for v in db.scalars(select(VideoVersion).where(VideoVersion.content_id == content.id)).all():
            video_ids.add(v.id)
    if job:
        for v in db.scalars(select(VideoVersion).where(VideoVersion.render_job_id == job.id)).all():
            video_ids.add(v.id)
    if video:
        video_ids.add(video.id)
    for vid in video_ids:
        v = db.get(VideoVersion, vid)
        if v is None:
            continue
        if v.storage_path:
            paths.append(v.storage_path)
        db.delete(v)
    db.flush()
    if job:
        db.execute(delete(RenderJob).where(RenderJob.id == job.id))
    if content:
        db.execute(delete(ContentItem).where(ContentItem.id == content.id))
    db.execute(delete(TestRun).where(TestRun.id == run.id))
    db.flush()
    audit(db, user, "test_studio.run_delete", "test_run", str(run.id), str(run.project_id),
          {"content_id": content_id, "video_version_id": video_id}, request)
    db.commit()
    deleted: list[str] = []
    seen: set[str] = set()
    renderer_paths: list[str] = []
    seen_paths: set[str] = set()
    for p in paths:
        if not p or p in seen_paths:
            continue
        seen_paths.add(p)
        if p.startswith("/opt/top5-render/renders"):
            renderer_paths.append(p)
            parent = os.path.dirname(p)
            if parent.startswith("/opt/top5-render/renders") and parent != "/opt/top5-render/renders":
                renderer_paths.append(parent)
    local_paths = [p for p in paths if not p.startswith("/opt/top5-render/renders")]
    if renderer_paths:
        try:
            req = urllib.request.Request(
                f"{RENDERER_URL}/delete",
                data=json.dumps({"paths": renderer_paths}).encode(),
                headers={
                    "Authorization": f"Bearer {_renderer_token()}",
                    "Content-Type": "application/json",
                },
                method="POST",
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                result = json.loads(resp.read())
            deleted.extend(result.get("deleted_files", []))
        except Exception as exc:  # noqa: BLE001 - best-effort media cleanup
            logger.warning("renderer delete failed: %s", exc)
            for p in renderer_paths:
                try:
                    if os.path.isdir(p):
                        shutil.rmtree(p)
                    elif os.path.isfile(p):
                        os.remove(p)
                    deleted.append(p)
                except OSError:
                    pass
    for p in local_paths:
        if not p or p in seen:
            continue
        seen.add(p)
        try:
            if os.path.isdir(p):
                shutil.rmtree(p)
                deleted.append(p)
            elif os.path.isfile(p):
                os.remove(p)
                deleted.append(p)
        except OSError:
            pass
    deleted = list(dict.fromkeys(deleted))
    return {"ok": True, "deleted_files": deleted}


@router.post("/runs/{run_id}/estimate")
def estimate(run_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_or_404(db, run_id)
    _project(db, user, str(run.project_id), "viewer")
    result = test_studio.estimate_run(db, run)
    return result


@router.post("/runs/{run_id}/execute")
def execute(run_id: str, body: dict[str, Any] | None = None, request: Request = None,
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_or_404(db, run_id)
    _project(db, user, str(run.project_id), "editor")
    body = body or {}
    full = bool(body.get("full") or body.get("execution_mode") == "full_render")
    confirmed = bool(body.get("confirmed_over_budget"))
    try:
        result = test_studio.execute_run(db, run, full=full, confirmed_over_budget=confirmed)
    except PermissionError as exc:
        raise HTTPException(status_code=409, detail={"code": "budget_blocked", "message": str(exc)})
    except ValueError as exc:
        raise HTTPException(status_code=409, detail={"code": "run_not_executable", "message": str(exc)})
    audit(db, user, "test_studio.run_execute", "test_run", str(run.id), str(run.project_id),
          {"full": full, "status": result.get("status")}, request)
    db.commit()
    return result


@router.post("/runs/{run_id}/cancel")
def cancel(run_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_or_404(db, run_id)
    _project(db, user, str(run.project_id), "editor")
    result = test_studio.cancel_run(db, run)
    audit(db, user, "test_studio.run_cancel", "test_run", str(run.id), str(run.project_id), {}, request)
    db.commit()
    return test_studio.run_detail(db, result)


@router.post("/runs/{run_id}/promote")
def promote(run_id: str, body: dict[str, Any] | None = None, request: Request = None,
           user: User = Depends(current_user), db: Session = Depends(get_db)):
    run = _run_or_404(db, run_id)
    _project(db, user, str(run.project_id), "manager")
    body = body or {}
    try:
        result = test_studio.promote_configuration(
            db, run, user=user, changelog=body.get("changelog") or "",
            confirm=bool(body.get("confirm")),
        )
    except PermissionError as exc:
        raise HTTPException(status_code=403, detail={"code": "confirmation_required", "message": str(exc)})
    audit(db, user, "test_studio.promote", "project_config_version", str(run.project_id), str(run.project_id),
          {"test_run_id": str(run.id)}, request)
    db.commit()
    return result