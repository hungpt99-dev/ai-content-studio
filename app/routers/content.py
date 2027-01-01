from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user
from ..models import (
    AIProjectConfig,
    ApprovalRecord,
    ContentItem,
    ContentVersion,
    PublishingJob,
    RenderJob,
    Prompt,
    PromptVersion,
    Project,
    ProjectMember,
    StyleTemplate,
    Script,
    Storyboard,
    User,
    VideoVersion,
    Workflow,
    WorkflowExecution,
    utcnow,
)
from ..services.integrations import IntegrationError, render_video
from ..services.llm import complete, parse_json, resolve_template
from ..services import cost as cost_service

router = APIRouter(prefix="/api", tags=["content"])


class CreateContent(BaseModel):
    project_id: str
    title: str = Field(min_length=2, max_length=240)
    description: str | None = None
    topic: str | None = None
    angle: str | None = None
    format: str = "short_video"
    target_platform: str = "tiktok"
    hook: str | None = None
    verdict: str | None = None
    cta: str | None = None
    scenes: list[dict[str, Any]] = []
    template_id: str | None = None
    template_version: str | None = None
    research: dict[str, Any] = {}
    assets: list[dict[str, Any]] = []


class UpdateContent(BaseModel):
    title: str | None = None
    description: str | None = None
    topic: str | None = None
    angle: str | None = None
    format: str | None = None
    target_platform: str | None = None
    status: str | None = None
    scheduled_at: str | None = None


class ScriptUpdate(BaseModel):
    hook: str | None = None
    verdict: str | None = None
    cta: str | None = None
    scenes: list[dict[str, Any]] | None = None
    confirm_replace_approved: bool = False


class RegenerateIn(BaseModel):
    scope: str  # full | video | hook | scene | verdict | cta | narration
    scene_id: str | None = None
    instruction: str | None = None


class RestoreIn(BaseModel):
    confirm: bool = False


class IdeasIn(BaseModel):
    project_id: str
    count: int = 5
    topic: str | None = None


def _project_for_user(db: Session, user: User, project_id: str) -> Project:
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "viewer")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return project


def _visible_project_ids(db: Session, user: User) -> list[uuid.UUID] | None:
    if user.global_role in ("owner", "admin"):
        return None
    return list(db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all())


def _get_content(db: Session, content_id: str, user: User, min_role: str = "viewer") -> ContentItem:
    content = db.get(ContentItem, uuid.UUID(content_id))
    if content is None:
        raise HTTPException(status_code=404, detail={"code": "content_not_found"})
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(content.project_id), min_role)
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return content


def _default_script(content: ContentItem) -> dict[str, Any]:
    hook = content.angle or content.topic or content.title
    return {
        "hook": hook,
        "scenes": [
            {"id": "s1", "start": 0, "dur": 8, "narration": "", "subtitle": content.title, "visual": "hook"}
        ],
        "verdict": "",
        "cta": "",
    }


def _make_version(
    db: Session, content: ContentItem, *, user: User, script: dict[str, Any], storyboard: dict[str, Any],
    research: dict[str, Any] | None = None, assets: list[dict[str, Any]] | None = None,
    changed: list[str] | None = None,
    template_id: str | None = None,
) -> ContentVersion:
    version = content.current_version + 1
    cv = ContentVersion(
        content_id=content.id, version=version, status="DRAFT", script=script, storyboard=storyboard,
        research=research or {}, assets=assets or [], created_by=user.id, changed_fields=changed or [],
        template_id=uuid.UUID(template_id) if template_id else None,
    )
    db.add(cv)
    db.flush()
    db.add(Script(content_version_id=cv.id, version=version, hook=script.get("hook"),
                  scenes=script.get("scenes", []), verdict=script.get("verdict"), cta=script.get("cta"),
                  updated_by=user.id))
    db.add(Storyboard(content_version_id=cv.id, version=version, scenes=storyboard.get("scenes", []),
                     notes=storyboard.get("notes")))
    content.current_version = version
    return cv


def _invalidate_approvals(db: Session, content: ContentItem, reason: str) -> int:
    rows = db.scalars(
        select(ApprovalRecord).where(ApprovalRecord.content_id == content.id, ApprovalRecord.invalidated_at.is_(None))
    ).all()
    for row in rows:
        row.invalidated_at = utcnow()
        row.invalidation_reason = reason
    return len(rows)


def _latest_video(db: Session, content_id: uuid.UUID) -> VideoVersion | None:
    return db.scalar(
        select(VideoVersion).where(VideoVersion.content_id == content_id).order_by(VideoVersion.version.desc()).limit(1)
    )


def _active_workflow(db: Session, project_id: uuid.UUID) -> Workflow | None:
    return db.scalar(
        select(Workflow).where(Workflow.project_id == project_id, Workflow.status == "active")
        .order_by(Workflow.updated_at.desc()).limit(1)
    )


def _content_summary(db: Session, content: ContentItem) -> dict[str, Any]:
    from ..services.cost import content_costs

    last_video = _latest_video(db, content.id)
    pending = db.scalar(
        select(func.count()).select_from(ApprovalRecord).where(
            ApprovalRecord.content_id == content.id, ApprovalRecord.invalidated_at.is_(None)
        )
    ) or 0
    return {
        "id": str(content.id), "project_id": str(content.project_id), "title": content.title,
        "topic": content.topic, "angle": content.angle, "format": content.format,
        "target_platform": content.target_platform, "status": content.status,
        "current_version": content.current_version, "published_url": content.published_url,
        "scheduled_at": content.scheduled_at, "created_at": content.created_at,
        "last_render_hash": last_video.render_hash if last_video else None,
        "last_video_version": last_video.version if last_video else None,
        "pending_approvals": pending,
        "costs": content_costs(db, content.id),
    }


@router.get("/content")
def list_content(
    project_id: str | None = Query(None),
    status: str | None = Query(None),
    q: str | None = Query(None),
    format: str | None = Query(None),
    platform: str | None = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    scope = _visible_project_ids(db, user)
    stmt = select(ContentItem)
    if scope is None:
        if project_id:
            stmt = stmt.where(ContentItem.project_id == uuid.UUID(project_id))
    else:
        if project_id and uuid.UUID(project_id) not in scope:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
        stmt = stmt.where(ContentItem.project_id.in_(scope))
    if status:
        stmt = stmt.where(ContentItem.status == status)
    if format:
        stmt = stmt.where(ContentItem.format == format)
    if platform:
        stmt = stmt.where(ContentItem.target_platform == platform)
    if q:
        like = f"%{q}%"
        stmt = stmt.where(ContentItem.title.ilike(like) | func.coalesce(ContentItem.topic, "").ilike(like))
    total = db.scalar(select(func.count()).select_from(ContentItem).where(
        ContentItem.project_id.in_(scope) if scope is not None else True
    ))
    rows = db.execute(stmt.order_by(ContentItem.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return {"items": [_content_summary(db, c) for c in rows], "page": page, "page_size": page_size, "total": total or 0}


@router.post("/content", status_code=201)
def create_content(body: CreateContent, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = _project_for_user(db, user, body.project_id)
    template_uuid = None
    if body.template_id:
        try:
            template_uuid = uuid.UUID(body.template_id)
        except ValueError:
            raise HTTPException(status_code=422, detail={"code": "invalid_template_id"}) from None
        template = db.get(StyleTemplate, template_uuid)
        if template is None:
            raise HTTPException(status_code=404, detail={"code": "template_not_found"})
        if template.project_id and template.project_id != project.id:
            raise HTTPException(status_code=400, detail={"code": "template_project_mismatch"})
        if template.status == "retired":
            raise HTTPException(status_code=409, detail={"code": "template_retired"})
    content = ContentItem(
        project_id=project.id, title=body.title.strip(), description=body.description, topic=body.topic,
        angle=body.angle, format=body.format, target_platform=body.target_platform,
        status="IDEA_CREATED", created_by=user.id,
    )
    db.add(content)
    db.flush()
    script = {
        "hook": body.hook or content.topic or content.title,
        "scenes": body.scenes or _default_script(content)["scenes"],
        "verdict": body.verdict or "",
        "cta": body.cta or "",
    }
    storyboard = {"scenes": [{"id": s.get("id"), "visual": s.get("visual", "placeholder"), "notes": ""} for s in script["scenes"]]}
    cv = _make_version(db, content, user=user, script=script, storyboard=storyboard,
                       research=body.research, assets=body.assets, changed=["created"],
                       template_id=body.template_id)
    audit(db, user, "content.create", "content_item", content.id, str(content.project_id),
          {"title": content.title, "version": cv.version,
           "template_id": str(template_uuid) if template_uuid else None}, request)
    db.commit()
    return {"id": str(content.id), "current_version": cv.version, "status": content.status,
            "template_id": str(template_uuid) if template_uuid else None,
            "template_version": body.template_version}


@router.get("/content/{content_id}")
def get_content(content_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user)
    project = db.get(Project, content.project_id)
    versions = db.scalars(
        select(ContentVersion).where(ContentVersion.content_id == content.id).order_by(ContentVersion.version.desc())
    ).all()
    current = versions[0]
    script = db.scalar(select(Script).where(Script.content_version_id == current.id))
    storyboard = db.scalar(select(Storyboard).where(Storyboard.content_version_id == current.id))
    videos = db.scalars(
        select(VideoVersion).where(VideoVersion.content_id == content.id).order_by(VideoVersion.version.desc())
    ).all()
    approvals = db.scalars(
        select(ApprovalRecord).where(ApprovalRecord.content_id == content.id).order_by(ApprovalRecord.created_at.desc())
    ).all()
    executions = db.scalars(
        select(WorkflowExecution).where(WorkflowExecution.content_id == content.id).order_by(WorkflowExecution.started_at.desc())
    ).all()
    return {
        "content": {
            "id": str(content.id), "project_id": str(content.project_id), "title": content.title,
            "description": content.description, "topic": content.topic, "angle": content.angle,
            "format": content.format, "target_platform": content.target_platform, "status": content.status,
            "current_version": content.current_version, "scheduled_at": content.scheduled_at,
            "published_url": content.published_url, "published_at": content.published_at,
            "archived_at": content.archived_at, "created_at": content.created_at,
            "project": {"id": str(project.id), "name": project.name} if project else None,
        },
        "current_version": {
            "id": str(current.id), "version": current.version, "status": current.status,
            "render_status": current.render_status, "qc_status": current.qc_status,
            "render_hash": current.render_hash, "script": current.script, "storyboard": current.storyboard,
            "research": current.research, "assets": current.assets,
            "script_rows": {"hook": script.hook, "verdict": script.verdict, "cta": script.cta, "scenes": script.scenes} if script else None,
        },
        "versions": [
            {"id": str(v.id), "version": v.version, "status": v.status, "render_status": v.render_status,
             "qc_status": v.qc_status, "render_hash": v.render_hash, "created_at": v.created_at,
             "changed_fields": v.changed_fields}
            for v in versions
        ],
        "videos": [
            {"id": str(v.id), "version": v.version, "status": v.status, "render_hash": v.render_hash,
             "storage_path": v.storage_path, "width": v.width, "height": v.height,
             "duration_seconds": v.duration_seconds, "filesize_bytes": v.filesize_bytes,
             "created_at": v.created_at, "template_version": v.template_version}
            for v in videos
        ],
        "approvals": [
            {"id": str(a.id), "decision": a.decision, "video_version_id": str(a.video_version_id),
             "decided_by": str(a.decided_by) if a.decided_by else None, "notes": a.notes,
             "created_at": a.created_at, "invalidated_at": a.invalidated_at,
             "invalidation_reason": a.invalidation_reason}
            for a in approvals
        ],
        "executions": [
            {"id": str(e.id), "status": e.status, "current_stage": e.current_stage, "error": e.error,
             "started_at": e.started_at, "finished_at": e.finished_at}
            for e in executions
        ],
        "costs": cost_service.content_costs(db, content.id),
        "video_costs": [
            cost_service.video_costs(db, v.id)
            for v in videos
        ],
    }


def _current_version_id(db: Session, content: ContentItem) -> uuid.UUID:
    row = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id, ContentVersion.version == content.current_version)
    )
    return row.id if row else uuid.uuid4()  # type: ignore[return-value]


@router.patch("/content/{content_id}")
def update_content(content_id: str, body: UpdateContent, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user, "editor")
    changes = body.model_dump(exclude_unset=True)
    if "status" in changes and changes["status"] in {"ARCHIVED"}:
        changes["status"] = "ARCHIVED"
    for key in ("title", "description", "topic", "angle", "format", "target_platform"):
        if key in changes:
            setattr(content, key, changes[key])
    if "status" in changes:
        content.status = changes["status"]
    if "scheduled_at" in changes:
        content.scheduled_at = datetime_from_iso(changes["scheduled_at"])
    audit(db, user, "content.update", "content_item", content.id, str(content.project_id), changes, request)
    db.commit()
    return {"ok": True, "updated": list(changes.keys())}


def datetime_from_iso(value: str | None):
    if not value:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None


@router.post("/content/{content_id}/duplicate", status_code=201)
def duplicate_content(content_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    source = _get_content(db, content_id, user, "editor")
    clone = ContentItem(
        project_id=source.project_id, title=f"{source.title} (copy)", description=source.description,
        topic=source.topic, angle=source.angle, format=source.format, target_platform=source.target_platform,
        status="IDEA_CREATED", created_by=user.id,
    )
    db.add(clone)
    db.flush()
    script = source.script if isinstance(source.script, dict) else {}
    cv = _make_version(db, clone, user=user, script=script or _default_script(clone),
                       storyboard={"scenes": []}, changed=["duplicate"])
    audit(db, user, "content.duplicate", "content_item", clone.id, str(clone.project_id), {"source": str(source.id)}, request)
    db.commit()
    return {"id": str(clone.id), "current_version": cv.version}


@router.post("/content/{content_id}/archive")
def archive_content(content_id: str, body: dict[str, Any] | None = None, request: Request = None,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user, "editor")
    content.status = "ARCHIVED"
    content.archived_at = utcnow()
    audit(db, user, "content.archive", "content_item", content.id, str(content.project_id),
          {"reason": (body or {}).get("reason")}, request)
    db.commit()
    return {"ok": True, "status": content.status}


@router.delete("/content/{content_id}")
def delete_content(content_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user, "manager")
    publishing = db.scalar(
        select(func.count()).select_from(PublishingJob).where(PublishingJob.content_id == content.id)
    ) or 0
    if publishing:
        raise HTTPException(status_code=409, detail={"code": "publishing_history_present",
                                                    "message": "Archive or unpublish this content before deleting it."})
    db.delete(content)
    audit(db, user, "content.delete", "content_item", content.id, str(content.project_id), {}, request)
    db.commit()
    return {"ok": True}


@router.get("/content/{content_id}/versions")
def list_versions(content_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user)
    rows = db.scalars(
        select(ContentVersion).where(ContentVersion.content_id == content.id).order_by(ContentVersion.version.desc())
    ).all()
    return {"items": [
        {"id": str(v.id), "version": v.version, "status": v.status, "render_status": v.render_status,
         "qc_status": v.qc_status, "render_hash": v.render_hash, "created_at": v.created_at,
         "changed_fields": v.changed_fields}
        for v in rows
    ]}


@router.post("/content/{content_id}/versions/{version}/restore", status_code=201)
def restore_version(content_id: str, version: int, body: RestoreIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if not body.confirm:
        raise HTTPException(status_code=400, detail={"code": "confirmation_required"})
    content = _get_content(db, content_id, user, "editor")
    source = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id, ContentVersion.version == version)
    )
    if source is None:
        raise HTTPException(status_code=404, detail={"code": "version_not_found"})
    script = source.script or {}
    storyboard = source.storyboard or {}
    cv = _make_version(db, content, user=user, script=script, storyboard=storyboard,
                       research=source.research, assets=source.assets, changed=[f"restore_v{version}"])
    invalidated = _invalidate_approvals(db, content, f"restored_version_{version}")
    content.status = "SCRIPT_EDITED"
    audit(db, user, "content.restore_version", "content_item", content.id, str(content.project_id),
          {"from_version": version, "new_version": cv.version, "approvals_invalidated": invalidated}, request)
    db.commit()
    return {"id": str(content.id), "current_version": cv.version, "approvals_invalidated": invalidated}


@router.patch("/content/{content_id}/script")
def update_script(content_id: str, body: ScriptUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user, "editor")
    current = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id, ContentVersion.version == content.current_version)
    )
    if current is None:
        raise HTTPException(status_code=404, detail={"code": "current_version_missing"})
    script = dict(current.script or {})
    if body.hook is not None:
        script["hook"] = body.hook
    if body.verdict is not None:
        script["verdict"] = body.verdict
    if body.cta is not None:
        script["cta"] = body.cta
    if body.scenes is not None:
        script["scenes"] = body.scenes

    approved = db.scalar(
        select(ApprovalRecord).where(ApprovalRecord.content_id == content.id, ApprovalRecord.decision == "approved")
        .order_by(ApprovalRecord.created_at.desc()).limit(1)
    )
    if approved and approved.invalidated_at is None and not body.confirm_replace_approved:
        raise HTTPException(status_code=409, detail={
            "code": "approved_content_requires_confirmation",
            "message": "This content has an active approval. Confirm replacement to create a new version and invalidate it.",
        })

    storyboard = dict(current.storyboard or {})
    cv = _make_version(db, content, user=user, script=script, storyboard=storyboard,
                       research=current.research, assets=current.assets, changed=["script_edited"])
    invalidated = _invalidate_approvals(db, content, "script_modified")
    content.status = "SCRIPT_EDITED"
    audit(db, user, "content.script_update", "content_item", content.id, str(content.project_id),
          {"new_version": cv.version, "approvals_invalidated": invalidated}, request)
    db.commit()
    return {"id": str(content.id), "current_version": cv.version, "approvals_invalidated": invalidated}


@router.post("/content/{content_id}/regenerate")
def regenerate_content(content_id: str, body: RegenerateIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = _get_content(db, content_id, user, "editor")
    if body.scope not in {"full", "video", "hook", "scene", "verdict", "cta", "narration"}:
        raise HTTPException(status_code=400, detail={"code": "invalid_scope"})

    if body.scope in {"full", "video"}:
        current = db.scalar(
            select(ContentVersion).where(ContentVersion.content_id == content.id, ContentVersion.version == content.current_version)
        )
        if current is None:
            raise HTTPException(status_code=404, detail={"code": "current_version_missing"})
        try:
            result = render_video(str(content.id), idempotency_key=f"regen-{content.id}-{utcnow().timestamp()}")
        except IntegrationError as exc:
            raise HTTPException(status_code=502, detail={"code": "render_failed", "message": str(exc), "detail": exc.detail})
        next_version = content.current_version + 1
        new_cv = ContentVersion(
            content_id=content.id, version=next_version, status="READY_FOR_REVIEW",
            script=current.script, storyboard=current.storyboard, research=current.research, assets=current.assets,
            render_hash=result.render_hash, render_status="rendered",
            qc_status="passed" if result.qc_pass else "failed",
            qc_report=result.raw.get("qc") or {}, created_by=user.id, changed_fields=[body.scope],
        )
        db.add(new_cv)
        db.flush()

        job = RenderJob(content_id=content.id, content_version_id=new_cv.id, template="hyperframes/top5",
                        output_path=result.output_path, render_hash=result.render_hash,
                        duration_seconds=result.duration_seconds, width=result.width, height=result.height,
                        status="succeeded" if result.qc_pass else "failed",
                        qc_status="passed" if result.qc_pass else "failed", qc_report=result.raw.get("qc") or {},
                        finished_at=utcnow())
        db.add(job)
        db.flush()
        video = VideoVersion(
            content_id=content.id, content_version_id=new_cv.id, version=next_version, render_job_id=job.id,
            storage_path=result.output_path, width=result.width, height=result.height,
            duration_seconds=result.duration_seconds, render_hash=result.render_hash,
            template_version="1.0.0", status="ready",
        )
        db.add(video)
        invalidated = _invalidate_approvals(db, content, "regenerated")
        content.status = "READY_FOR_REVIEW"
        content.current_version = next_version
        audit(db, user, "content.regenerate", "content_item", content.id, str(content.project_id),
              {"scope": body.scope, "new_version": next_version, "approvals_invalidated": invalidated}, request)
        db.commit()
        return {"id": str(content.id), "current_version": next_version, "video_id": str(video.id),
                "approvals_invalidated": invalidated, "render_hash": result.render_hash}

    # Section regeneration uses the project's script prompt and a configured provider.
    current = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id).order_by(ContentVersion.version.desc()).limit(1)
    )
    if current is None:
        raise HTTPException(status_code=404, detail={"code": "current_version_missing"})
    prompt = db.scalar(
        select(Prompt).where(Prompt.project_id == content.project_id, Prompt.category == "script-writing", Prompt.status == "active")
        .order_by(Prompt.current_version.desc()).limit(1)
    )
    script = dict(current.script or {})
    ai_config = db.scalar(
        select(AIProjectConfig).where(AIProjectConfig.project_id == content.project_id, AIProjectConfig.task == "script")
        .order_by(AIProjectConfig.is_default.desc()).limit(1)
    )
    if prompt is None or ai_config is None or ai_config.provider_connection_id is None:
        raise HTTPException(status_code=409, detail={
            "code": "ai_provider_unavailable",
            "message": "No project prompt/model is configured for this section. Configure AI Configuration in the project, then retry.",
        })
    variables = {
        "project_name": str(db.get(Project, content.project_id).name),
        "topic": content.topic or content.title,
        "target_audience": str(db.get(Project, content.project_id).target_audience or ""),
        "content_format": content.format,
        "brand_voice": str((db.get(Project, content.project_id).__dict__ or {}).get("tone_of_voice") or ""),
        "video_duration": "60",
    }
    if prompt.current_version:
        pv = db.scalar(
            PromptVersion.where(PromptVersion.prompt_id == prompt.id, PromptVersion.version == prompt.current_version)
        )
        system_prompt = pv.system_prompt if pv else prompt.system_prompt
        user_template = pv.user_template if pv else prompt.user_template
    else:
        system_prompt, user_template = prompt.system_prompt, prompt.user_template
    resolved = resolve_template(user_template, variables)
    focus = body.scope
    if body.scope == "scene":
        focus = f"scene:{body.scene_id}"
    result = complete(
        db, connection_id=str(ai_config.provider_connection_id), model=ai_config.model or prompt.model,
        system=system_prompt,
        user=f"{resolved}\n\nRegenerate the following {focus} with this instruction: {body.instruction or 'Improve it while keeping facts and facts intact.'}",
        temperature=prompt.temperature, max_tokens=prompt.max_tokens,
    )
    if not result.ok:
        raise HTTPException(status_code=409, detail={"code": result.error or "ai_generation_failed",
                                                    "message": "AI generation is unavailable for this request."})
    scenes = [dict(s) for s in (script.get("scenes") or [])]
    if body.scope == "scene" and body.scene_id:
        for scene in scenes:
            if scene.get("id") == body.scene_id:
                scene["narration"] = (result.text or "").strip()
    elif body.scope in {"hook", "verdict", "cta"}:
        script[body.scope] = (result.text or "").strip()
    else:
        script["hook"] = (result.text or "").strip()
    updated_script = {**script, "scenes": scenes}
    cv = _make_version(db, content, user=user, script=updated_script, storyboard=current.storyboard or {},
                       research=current.research, assets=current.assets, changed=[f"regenerated_{body.scope}"])
    invalidated = _invalidate_approvals(db, content, f"regenerated_{body.scope}")
    content.status = "SCRIPT_EDITED"
    content.current_version = cv.version
    audit(db, user, "content.regenerate_ai", "content_item", content.id, str(content.project_id),
          {"scope": body.scope, "new_version": cv.version, "approvals_invalidated": invalidated}, request)
    db.commit()
    return {"id": str(content.id), "current_version": cv.version, "approvals_invalidated": invalidated}


def script_scenes(content_version: ContentVersion) -> list[dict[str, Any]] | None:
    return (content_version.script or {}).get("scenes")


@router.post("/content/ideas")
def generate_ideas(body: IdeasIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = _project_for_user(db, user, body.project_id)
    prompt = db.scalar(
        select(Prompt).where(Prompt.project_id == project.id, Prompt.category == "idea-generation", Prompt.status == "active")
        .order_by(Prompt.current_version.desc()).limit(1)
    )
    ai_config = db.scalar(
        select(AIProjectConfig).where(AIProjectConfig.project_id == project.id, AIProjectConfig.task == "script")
        .order_by(AIProjectConfig.is_default.desc()).limit(1)
    )
    if prompt is None or ai_config is None or ai_config.provider_connection_id is None:
        raise HTTPException(status_code=409, detail={
            "code": "ai_provider_unavailable",
            "message": "Configure an AI prompt and model in the project before generating ideas.",
        })
    pv = db.scalar(
        PromptVersion.where(PromptVersion.prompt_id == prompt.id, PromptVersion.version == prompt.current_version)
    )
    variables = {
        "project_name": project.name, "topic": body.topic or "", "target_audience": project.target_audience or "",
        "content_format": "short_video", "brand_voice": project.description or "", "video_duration": "60",
        "research_context": "",
    }
    resolved = resolve_template(pv.user_template if pv else prompt.user_template, variables)
    result = complete(
        db, connection_id=str(ai_config.provider_connection_id), model=ai_config.model or prompt.model,
        system=pv.system_prompt if pv else prompt.system_prompt, user=resolved,
        temperature=prompt.temperature, max_tokens=prompt.max_tokens,
    )
    if not result.ok:
        raise HTTPException(status_code=409, detail={"code": result.error or "ai_generation_failed",
                                                    "message": "AI idea generation is unavailable."})
    parsed = parse_json(result.text)
    if isinstance(parsed, dict):
        parsed = parsed.get("ideas") or parsed.get("content") or []
    if not isinstance(parsed, list):
        raise HTTPException(status_code=502, detail={"code": "unexpected_ai_output", "message": "The model returned an unexpected format."})
    return {"ideas": parsed[: max(1, body.count)], "model": result.model}
