from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user
from ..models import (
    ApprovalRecord,
    ContentItem,
    ContentVersion,
    MediaAsset,
    Project,
    PublishingJob,
    RenderJob,
    User,
    VideoVersion,
    Workflow,
    WorkflowExecution,
    WorkflowStageExecution,
    WorkflowTemplate,
    WorkflowVersion,
    utcnow,
)
from ..services.integrations import IntegrationError, render_video

router = APIRouter(tags=["workflows"])

STAGE_TYPES = {"research", "script", "assets", "storyboard", "tts", "render", "qc", "approval", "publish", "notify"}


class StageIn(BaseModel):
    key: str
    name: str
    type: str
    enabled: bool = True
    order_index: int = 0
    prompt_id: str | None = None
    prompt: str | None = None
    model: str | None = None
    timeout_s: int = 300
    retry: int = 1
    approval_required: bool = False
    template: str | None = None
    platform: str | None = None
    social_account_id: str | None = None
    depends_on: list[str] = []
    condition: str | None = None
    input_mapping: dict[str, Any] = {}
    output_mapping: dict[str, Any] = {}


class WorkflowCreate(BaseModel):
    template_key: str | None = None
    name: str | None = None
    stages: list[StageIn] | None = None
    trigger_type: str = "manual"
    schedule_cron: str | None = None
    changelog: str | None = None


class SettingsUpdate(BaseModel):
    stages: list[StageIn] | None = None
    trigger_type: str | None = None
    schedule_cron: str | None = None
    changelog: str | None = None


class ExecuteIn(BaseModel):
    content_id: str | None = None
    from_stage: str | None = None


def _workflow_or_404(db: Session, workflow_id: str) -> Workflow:
    wf = db.get(Workflow, uuid.UUID(workflow_id))
    if wf is None:
        raise HTTPException(status_code=404, detail={"code": "workflow_not_found"})
    return wf


def _version_or_404(db: Session, workflow_id: uuid.UUID, version: int) -> WorkflowVersion:
    row = db.scalar(select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow_id, WorkflowVersion.version == version))
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "workflow_version_not_found"})
    return row


def _validate_workflow_version(version: WorkflowVersion) -> tuple[list[str], list[str]]:
    """Structural validation: order/types, required prompt/template, limits, cron."""
    import re

    errors: list[str] = []
    warnings: list[str] = []
    stages = version.stages or []
    if not stages:
        return ["workflow has no stages"], warnings

    seen: set[str] = set()
    enabled: list[tuple[int, dict[str, Any]]] = []
    for i, s in enumerate(stages):
        key = str(s.get("key") or f"stage_{i}")
        if not s.get("key"):
            errors.append(f"stage {i} is missing a key")
        if key in seen:
            errors.append(f"duplicate stage key: {key}")
        seen.add(key)
        if s.get("type") not in STAGE_TYPES:
            errors.append(f"stage {key} has invalid type {s.get('type')!r}")
        if not s.get("name"):
            warnings.append(f"stage {key} has no name")
        if not s.get("enabled", True):
            continue
        enabled.append((i, s))
        timeout = s.get("timeout_s", 300)
        if not isinstance(timeout, int) or not (1 <= timeout <= 3600):
            errors.append(f"stage {key}: timeout_s must be an integer 1..3600")
        retry = s.get("retry", 1)
        if not isinstance(retry, int) or not (0 <= retry <= 5):
            errors.append(f"stage {key}: retry must be an integer 0..5")
        typ = s.get("type")
        if typ in {"research", "script", "storyboard", "tts"} and not (
            s.get("prompt_id") or (s.get("input_mapping") or {}).get("prompt")
        ):
            errors.append(f"stage {key} ({typ}) needs a prompt_id or a prompt input")
        if typ == "render" and not (s.get("template") or s.get("template_id")):
            errors.append(f"stage {key} (render) needs a template")
        if typ == "publish" and not (s.get("platform") or s.get("social_account_id")):
            warnings.append(f"stage {key} (publish) has no platform/social account; it will be blocked until configured")
        for dep in (s.get("depends_on") or []):
            if dep not in seen:
                errors.append(f"stage {key} depends on unknown stage {dep}")

    order_counts: dict[int, int] = {}
    for s in stages:
        oi = s.get("order_index", 0)
        order_counts[oi] = order_counts.get(oi, 0) + 1
    for oi, n in order_counts.items():
        if n > 1:
            errors.append(f"order_index {oi} is duplicated")

    enabled_keys = [s.get("key") for _, s in enabled]
    pos = {k: i for i, k in enumerate(enabled_keys)}
    for _, s in enabled:
        key = s.get("key")
        for dep in (s.get("depends_on") or []):
            if dep in pos and pos[dep] > pos.get(key, 10**9):
                errors.append(f"stage {key} depends on {dep}, which comes later")

    settings = version.settings or {}
    trigger = settings.get("trigger") or "manual"
    cron = settings.get("schedule_cron")
    if trigger == "schedule":
        if not cron:
            errors.append("scheduled workflow needs schedule_cron")
        else:
            parts = str(cron).split()
            if len(parts) != 5:
                errors.append("schedule_cron must have 5 fields (minute hour day month weekday)")
            elif not all(re.fullmatch(r"[*0-9,/-]+", p) for p in parts):
                errors.append("schedule_cron contains an invalid field")
    return errors, warnings


def _valid_approval(db: Session, content: ContentItem, video: VideoVersion | None) -> ApprovalRecord | None:
    if video is None:
        return None
    return db.scalar(
        select(ApprovalRecord).where(
            ApprovalRecord.content_id == content.id,
            ApprovalRecord.decision == "approved",
            ApprovalRecord.invalidated_at.is_(None),
            ApprovalRecord.video_version_id == video.id,
        ).order_by(ApprovalRecord.created_at.desc()).limit(1)
    )


def _stages_from_template(template: WorkflowTemplate) -> list[dict[str, Any]]:
    return [dict(s) for s in (template.stages or [])]


def ensure_workflow_for_project(
    db: Session, project: Project, template_key: str, *, schedule_cron: str | None = None,
    actor: User | None = None, request: Request | None = None,
) -> Workflow:
    existing = db.scalar(select(Workflow).where(Workflow.project_id == project.id, Workflow.key == template_key))
    if existing:
        return existing
    template = db.scalar(select(WorkflowTemplate).where(WorkflowTemplate.key == template_key))
    if template is None:
        raise RuntimeError(f"unknown workflow template: {template_key}")
    stages = _stages_from_template(template)
    wf = Workflow(
        project_id=project.id, template_id=template.id, key=template.key,
        name=template.name, status="draft", trigger_type="schedule" if schedule_cron else "manual",
        schedule_cron=schedule_cron, current_version=1,
    )
    db.add(wf)
    db.flush()
    db.add(WorkflowVersion(
        workflow_id=wf.id, version=1, stages=stages, settings={"trigger": wf.trigger_type, "schedule_cron": schedule_cron},
        changelog="Initial version from template", created_by=actor.id if actor else None, status="draft",
    ))
    wf.current_version = 1
    return wf


def clone_workflow(db: Session, source_project: Project, source: Workflow, *, actor: User, request: Request | None = None) -> Workflow:
    src_version = _version_or_404(db, source.id, source.current_version)
    wf = Workflow(
        project_id=source_project.id, template_id=source.template_id, key=f"{source.key}-copy",
        name=f"{source.name} (copy)", status="draft", trigger_type=source.trigger_type,
        schedule_cron=source.schedule_cron, current_version=1,
    )
    db.add(wf)
    db.flush()
    db.add(WorkflowVersion(
        workflow_id=wf.id, version=1, stages=src_version.stages, settings=dict(src_version.settings or {}),
        changelog="Copied from another project", created_by=actor.id, status="draft",
    ))
    audit(db, actor, "workflow.duplicate", "workflow", str(wf.id), str(source_project.id), {"source": str(source.id)}, request)
    return wf


@router.get("/api/workflow-templates")
def list_templates(db: Session = Depends(get_db), user: User = Depends(current_user)):
    rows = db.scalars(select(WorkflowTemplate).order_by(WorkflowTemplate.key)).all()
    return {
        "items": [
            {"id": str(t.id), "key": t.key, "name": t.name, "description": t.description, "stages": t.stages, "is_preset": t.is_preset}
            for t in rows
        ]
    }


@router.get("/api/projects/{project_id}/workflow")
def get_project_workflow(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "viewer")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    wf = db.scalar(select(Workflow).where(Workflow.project_id == project.id).order_by(Workflow.created_at.desc()))
    if wf is None:
        return {"workflow": None, "templates": [_template_out(t) for t in db.scalars(select(WorkflowTemplate).order_by(WorkflowTemplate.key)).all()]}
    version = _version_or_404(db, wf.id, wf.current_version)
    executions = db.scalars(
        select(WorkflowExecution).where(WorkflowExecution.workflow_id == wf.id).order_by(WorkflowExecution.started_at.desc()).limit(20)
    ).all()
    return {
        "workflow": _workflow_out(wf, version),
        "versions": [
            {"version": v.version, "changelog": v.changelog, "created_at": v.created_at,
             "status": v.status or "active", "is_current": v.version == wf.current_version,
             "stage_count": len(v.stages or [])}
            for v in db.scalars(select(WorkflowVersion).where(WorkflowVersion.workflow_id == wf.id).order_by(WorkflowVersion.version.desc())).all()
        ],
        "recent_executions": [_execution_out(e) for e in executions],
    }


def _template_out(t: WorkflowTemplate) -> dict[str, Any]:
    return {"id": str(t.id), "key": t.key, "name": t.name, "description": t.description, "stages": t.stages}


def _workflow_out(wf: Workflow, version: WorkflowVersion | None = None) -> dict[str, Any]:
    version = version or _version_or_404(db_session(), wf.id, wf.current_version)
    return {
        "id": str(wf.id), "name": wf.name, "key": wf.key, "status": wf.status,
        "current_version": wf.current_version, "trigger_type": wf.trigger_type,
        "schedule_cron": wf.schedule_cron, "template_id": str(wf.template_id) if wf.template_id else None,
        "stages": version.stages or [], "settings": version.settings or {},
        "version_status": version.status or "active", "active_version": wf.current_version,
    }


def db_session():
    from ..db import SessionLocal

    return SessionLocal()


@router.post("/api/projects/{project_id}/workflow", status_code=201)
def create_workflow(project_id: str, body: WorkflowCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "manager")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})

    if body.stages:
        stages = [s.model_dump() for s in body.stages]
        for i, s in enumerate(stages):
            s.setdefault("order_index", i)
            if s.get("type") not in STAGE_TYPES:
                raise HTTPException(status_code=400, detail={"code": "invalid_stage_type", "stage": s["key"]})
        template_id = None
    else:
        template = db.scalar(select(WorkflowTemplate).where(WorkflowTemplate.key == body.template_key))
        if template is None:
            raise HTTPException(status_code=404, detail={"code": "template_not_found"})
        stages = _stages_from_template(template)
        template_id = template.id

    wf = Workflow(
        project_id=project.id, template_id=template_id, key=body.template_key or f"custom-{uuid.uuid4().hex[:6]}",
        name=body.name or "Custom workflow", status="draft", trigger_type=body.trigger_type,
        schedule_cron=body.schedule_cron, current_version=1,
    )
    db.add(wf)
    db.flush()
    db.add(WorkflowVersion(workflow_id=wf.id, version=1, stages=stages, settings={"trigger": body.trigger_type},
                          changelog=body.changelog or "Initial version", created_by=user.id, status="draft"))
    audit(db, user, "workflow.create", "workflow", str(wf.id), str(project.id), {"name": wf.name}, request)
    db.commit()
    return {"id": str(wf.id), "name": wf.name}


@router.get("/api/workflows/{workflow_id}")
def get_workflow(workflow_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    version = _version_or_404(db, wf.id, wf.current_version)
    project = db.get(Project, wf.project_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "viewer")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    executions = db.scalars(
        select(WorkflowExecution).where(WorkflowExecution.workflow_id == wf.id).order_by(WorkflowExecution.started_at.desc()).limit(50)
    ).all()
    return {
        "workflow": _workflow_out(wf, version),
        "versions": [
            {"version": v.version, "changelog": v.changelog, "created_at": v.created_at, "stages": v.stages}
            for v in db.scalars(select(WorkflowVersion).where(WorkflowVersion.workflow_id == wf.id).order_by(WorkflowVersion.version.desc())).all()
        ],
        "executions": [_execution_out(e) for e in executions],
        "project": {"id": str(project.id), "name": project.name} if project else None,
    }


@router.patch("/api/workflows/{workflow_id}")
def update_workflow(workflow_id: str, body: SettingsUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    version = _version_or_404(db, wf.id, wf.current_version)
    new_version = wf.current_version + 1
    stages = [s.model_dump() for s in body.stages] if body.stages else version.stages
    if body.stages:
        for i, s in enumerate(stages):
            s.setdefault("order_index", i)
    settings = dict(version.settings or {})
    if body.trigger_type:
        settings["trigger"] = body.trigger_type
    if body.schedule_cron is not None:
        settings["schedule_cron"] = body.schedule_cron or None
    errors, warnings = _validate_workflow_version(WorkflowVersion(stages=stages, settings=settings))
    # Saving creates a draft: the active/current version and every running job stay pinned.
    db.add(WorkflowVersion(
        workflow_id=wf.id, version=new_version, stages=stages, settings=settings,
        changelog=body.changelog or "Updated workflow configuration", created_by=user.id, status="draft",
    ))
    audit(db, user, "workflow.update", "workflow", wf.id, str(wf.project_id),
          {"version": new_version, "status": "draft"}, request)
    db.commit()
    return {"ok": True, "version": new_version, "status": "draft",
            "current_version": wf.current_version,
            "validation": {"ok": not errors, "errors": errors, "warnings": warnings}}


@router.post("/api/workflows/{workflow_id}/rollback")
def rollback_workflow(workflow_id: str, body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    target = _version_or_404(db, wf.id, int(body.get("version", 0)))
    new_version = wf.current_version + 1
    version = WorkflowVersion(
        workflow_id=wf.id, version=new_version, stages=target.stages, settings=dict(target.settings or {}),
        changelog=f"Rolled back to version {target.version}", created_by=user.id, status="approved",
    )
    db.add(version)
    db.flush()
    _activate_version(db, wf, version, user, request)
    audit(db, user, "workflow.rollback", "workflow", wf.id, str(wf.project_id), {"to_version": target.version}, request)
    return {"ok": True, "version": version.version, "status": "active", "current_version": wf.current_version}


@router.post("/api/workflows/{workflow_id}/activate")
def activate_workflow(workflow_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    wf.status = "active"
    audit(db, user, "workflow.activate", "workflow", wf.id, str(wf.project_id), {}, request)
    db.commit()
    return {"ok": True, "status": wf.status}


@router.post("/api/workflows/{workflow_id}/versions/{version}/validate")
def validate_workflow_version(workflow_id: str, version: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "viewer")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    v = _version_or_404(db, wf.id, version)
    errors, warnings = _validate_workflow_version(v)
    return {"ok": not errors, "version": v.version, "status": v.status or "active",
            "errors": errors, "warnings": warnings}


def _activate_version(db: Session, wf: Workflow, v: WorkflowVersion, user: User, request: Request) -> dict:
    previous = db.scalar(
        select(WorkflowVersion).where(
            WorkflowVersion.workflow_id == wf.id,
            WorkflowVersion.status == "active",
            WorkflowVersion.version != v.version,
        ).limit(1)
    )
    if previous is not None:
        previous.status = "approved"
    v.status = "active"
    wf.current_version = v.version
    wf.status = "active"
    settings = v.settings or {}
    if settings.get("trigger"):
        wf.trigger_type = settings["trigger"]
    if "schedule_cron" in settings:
        wf.schedule_cron = settings["schedule_cron"] or None
    audit(db, user, "workflow.version_activate", "workflow", wf.id, str(wf.project_id), {"version": v.version}, request)
    db.commit()
    return {"ok": True, "version": v.version, "status": "active", "current_version": wf.current_version}


@router.post("/api/workflows/{workflow_id}/versions/{version}/approve")
def approve_workflow_version(workflow_id: str, version: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    v = _version_or_404(db, wf.id, version)
    if (v.status or "active") == "active" and wf.current_version == v.version:
        return {"ok": True, "version": v.version, "status": "active"}
    v.status = "approved"
    audit(db, user, "workflow.version_approve", "workflow", wf.id, str(wf.project_id), {"version": v.version}, request)
    db.commit()
    return {"ok": True, "version": v.version, "status": "approved"}


@router.post("/api/workflows/{workflow_id}/versions/{version}/activate")
def activate_workflow_version(workflow_id: str, version: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    v = _version_or_404(db, wf.id, version)
    if (v.status or "active") not in ("approved", "active"):
        raise HTTPException(status_code=409, detail={"code": "version_not_approved", "message": "Approve this version before activating it"})
    return _activate_version(db, wf, v, user, request)


@router.post("/api/workflows/{workflow_id}/archive")
def archive_workflow(workflow_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    wf.status = "archived"
    audit(db, user, "workflow.archive", "workflow", wf.id, str(wf.project_id), {}, request)
    db.commit()
    return {"ok": True, "status": wf.status}


def _execution_out(e: WorkflowExecution) -> dict[str, Any]:
    stages = []
    from ..db import SessionLocal

    db = SessionLocal()
    try:
        stages = db.scalars(
            select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == e.id).order_by(WorkflowStageExecution.order_index)
        ).all()
    finally:
        db.close()
    return {
        "id": str(e.id), "status": e.status, "current_stage": e.current_stage,
        "trigger_type": e.trigger_type, "workflow_version": e.workflow_version,
        "content_id": str(e.content_id) if e.content_id else None,
        "n8n_execution_id": e.n8n_execution_id, "error": e.error,
        "started_at": e.started_at, "finished_at": e.finished_at, "duration_ms": e.duration_ms,
        "stages": [
            {"key": s.stage_key, "name": s.stage_name, "status": s.status, "attempt": s.attempt,
             "duration_ms": s.duration_ms, "error": s.error}
            for s in stages
        ],
    }


@router.post("/api/workflows/{workflow_id}/execute", status_code=202)
def execute_workflow(workflow_id: str, body: ExecuteIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    wf = _workflow_or_404(db, workflow_id)
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})

    content_id = body.content_id
    if not content_id:
        raise HTTPException(status_code=400, detail={"code": "content_id_required", "message": "Select a content item to run"})
    content = db.get(ContentItem, uuid.UUID(content_id))
    if content is None or content.project_id != project.id:
        raise HTTPException(status_code=400, detail={"code": "content_not_in_project"})

    version = _version_or_404(db, wf.id, wf.current_version)
    if (version.status or "active") != "active":
        raise HTTPException(status_code=409, detail={"code": "workflow_not_active", "message": "Approve and activate a workflow version before running"})
    all_stages = [s for s in (version.stages or []) if s.get("enabled", True)]
    start_idx = 0
    if body.from_stage:
        start_idx = next((i for i, s in enumerate(all_stages) if s.get("key") == body.from_stage), None)
        if start_idx is None:
            raise HTTPException(status_code=400, detail={"code": "stage_not_found"})

    execution = WorkflowExecution(
        workflow_id=wf.id, workflow_version=wf.current_version, status="running",
        current_stage=all_stages[start_idx].get("key") if all_stages else None, trigger_type="manual",
        triggered_by=user.id, content_id=content.id,
    )
    db.add(execution)
    db.flush()
    for i, s in enumerate(all_stages):
        db.add(WorkflowStageExecution(
            execution_id=execution.id, order_index=i, stage_key=s.get("key"), stage_name=s.get("name"),
            status="pending",
        ))
    if start_idx > 0:
        for i in range(start_idx):
            row = db.scalar(select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == execution.id, WorkflowStageExecution.order_index == i))
            if row is not None:
                row.status = "skipped"
                row.error = "skipped: run started from a later stage"
                row.finished_at = utcnow()
    db.commit()
    db.refresh(execution)

    try:
        result = _run_stages(db, execution, project, content, all_stages, user, request, start_index=start_idx, approval=None)
    except Exception as exc:
        execution.status = "failed"
        execution.error = str(exc)[:2000]
        execution.finished_at = utcnow()
        current = db.scalar(select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == execution.id,
                                                               WorkflowStageExecution.status.in_(["running", "pending"]))
                           .order_by(WorkflowStageExecution.order_index).limit(1))
        if current is not None:
            current.status = "failed"
            current.error = str(exc)[:2000]
            current.finished_at = utcnow()
        db.commit()
        raise HTTPException(status_code=500, detail={"code": "execution_failed", "message": str(exc)[:500]})
    execution.status = result["status"]
    execution.current_stage = result.get("current_stage")
    execution.error = result.get("error")
    execution.finished_at = utcnow()
    execution.duration_ms = result.get("duration_ms")
    db.commit()
    return {"execution_id": str(execution.id), "status": execution.status,
            "current_stage": result.get("current_stage"), "paused": bool(result.get("paused"))}


def _run_stages(db: Session, execution: WorkflowExecution, project: Project, content: ContentItem | None,
                stages: list[dict[str, Any]], user: User, request: Request,
                start_index: int = 0, approval: ApprovalRecord | None = None) -> dict[str, Any]:
    import time

    started = time.time()
    if content is None:
        _finish_stage(db, execution, 0, "error", "content_id required for production run")
        return {"status": "failed", "error": "content_id is required", "duration_ms": int((time.time() - started) * 1000)}

    # Ensure the content has a current version to render from.
    content_version = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id)
        .order_by(ContentVersion.version.desc()).limit(1)
    )
    if content_version is None:
        content_version = _create_content_version(db, content, user)
    if content_version is None:
        _finish_stage(db, execution, 0, "error", "no content version available")
        return {"status": "failed", "error": "no content version", "duration_ms": int((time.time() - started) * 1000)}

    video: VideoVersion | None = None
    for i, stage in enumerate(stages):
        if i < start_index:
            continue
        stage_row = db.scalar(
            select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == execution.id, WorkflowStageExecution.order_index == i)
        )
        if stage_row is None:
            continue
        stage_type = stage.get("type")
        _start_stage(db, stage_row, stage)
        if stage_type == "render":
            try:
                result = render_video(str(content.id), idempotency_key=f"{content.id}-{execution.id}")
                next_version = content_version.version + 1
                new_cv = ContentVersion(
                    content_id=content.id, version=next_version, status="READY_FOR_REVIEW",
                    script=content_version.script, storyboard=content_version.storyboard,
                    research=content_version.research, assets=content_version.assets,
                    render_hash=result.render_hash, render_status="rendered",
                    qc_status="passed" if result.qc_pass else "failed",
                    qc_report=result.raw.get("qc") or {}, created_by=user.id,
                    changed_fields=["render"],
                )
                db.add(new_cv)
                db.flush()
                render_job = RenderJob(
                    content_id=content.id, content_version_id=new_cv.id,
                    template=stage.get("template") or "hyperframes/top5",
                    output_path=result.output_path, render_hash=result.render_hash,
                    duration_seconds=result.duration_seconds, width=result.width, height=result.height,
                    status="succeeded" if result.qc_pass else "failed",
                    qc_status="passed" if result.qc_pass else "failed",
                    qc_report=result.raw.get("qc") or {},
                    finished_at=utcnow(),
                )
                db.add(render_job)
                db.flush()
                video = VideoVersion(
                    content_id=content.id, content_version_id=new_cv.id, version=next_version,
                    render_job_id=render_job.id, storage_path=result.output_path,
                    width=result.width, height=result.height, duration_seconds=result.duration_seconds,
                    render_hash=result.render_hash, template_version=stage.get("template_version") or "1.0.0",
                    status="ready",
                )
                db.add(video)
                db.flush()
                content_version.render_status = "rendered"
                content_version.qc_status = "passed" if result.qc_pass else "failed"
                content_version.render_hash = result.render_hash
                content_version.video_asset_id = _ensure_asset(db, project, result, content, user)
                content.status = "READY_FOR_REVIEW"
                content.current_version = next_version
                stage_row.status = "succeeded"
                _finish_stage(db, stage_row, "succeeded")
            except IntegrationError as exc:
                stage_row.status = "failed"
                stage_row.error = str(exc)
                _finish_stage(db, stage_row, "failed", exc.detail)
                execution.status = "failed"
                execution.current_stage = stage.get("key")
                return {"status": "failed", "error": str(exc), "current_stage": stage.get("key"),
                        "duration_ms": int((time.time() - started) * 1000)}
        elif stage_type == "qc":
            stage_row.status = "skipped"
            stage_row.error = "QC is performed by the render adapter"
            _finish_stage(db, stage_row, "skipped", "qc handled by render")
        elif stage_type == "approval":
            requires_review = bool(stage.get("approval_required", True))
            if not requires_review:
                stage_row.status = "succeeded"
                stage_row.output_data = {"requires_review": False}
                _finish_stage(db, stage_row, "succeeded")
                continue
            if approval is None:
                stage_row.status = "waiting"
                stage_row.output_data = {"gate": "approval", "requires_review": True,
                                        "message": "Awaiting dashboard approval for the current video version"}
                execution.status = "awaiting_approval"
                execution.current_stage = stage.get("key")
                db.commit()
                return {"status": "awaiting_approval", "paused": True,
                        "current_stage": stage.get("key"),
                        "duration_ms": int((time.time() - started) * 1000)}
            stage_row.status = "succeeded"
            stage_row.output_data = {"requires_review": True, "approved": True,
                                    "approval_id": str(approval.id),
                                    "video_version_id": str(approval.video_version_id)}
            _finish_stage(db, stage_row, "succeeded")
            continue
        elif stage_type == "publish":
            current_video = video or db.scalar(
                select(VideoVersion).where(VideoVersion.content_id == content.id)
                .order_by(VideoVersion.version.desc()).limit(1)
            )
            approval = approval if (approval is not None and approval.video_version_id == current_video.id) else None
            if approval is None:
                approval = _valid_approval(db, content, current_video)
            valid = approval is not None
            job = db.scalar(
                select(PublishingJob).where(PublishingJob.content_id == content.id)
                .order_by(PublishingJob.created_at.desc()).limit(1)
            )
            if not valid:
                job = job or PublishingJob(
                    project_id=project.id, content_id=content.id, video_version_id=content_version.id,
                    social_account_id=None, platform="tiktok", status="blocked",
                    error="No valid approval for the current video version",
                )
                db.add(job)
                stage_row.status = "blocked"
                stage_row.output_data = {"blocked_reason": "approval_required"}
                _finish_stage(db, stage_row, "blocked", "approval required")
                execution.status = "awaiting_approval"
                execution.current_stage = stage.get("key")
                db.commit()
                return {"status": "awaiting_approval", "paused": True,
                        "current_stage": stage.get("key"),
                        "duration_ms": int((time.time() - started) * 1000)}
            else:
                stage_row.status = "skipped"
                stage_row.output_data = {"publish": "platform adapter not configured",
                                        "approval_id": str(approval.id),
                                        "video_version_id": str(approval.video_version_id)}
                _finish_stage(db, stage_row, "skipped", "approval valid; no publishing adapter configured")
        elif stage_type in {"research", "script", "assets", "storyboard", "tts", "notify"}:
            # AI/stage integrations are only claimed when a provider is configured.
            stage_row.status = "skipped"
            stage_row.error = "No provider/integration configured for this stage"
            _finish_stage(db, stage_row, "skipped", "not configured")
        else:
            stage_row.status = "skipped"
            _finish_stage(db, stage_row, "skipped")

    return {"status": "succeeded", "current_stage": execution.current_stage,
            "duration_ms": int((time.time() - started) * 1000)}


def _start_stage(db: Session, row: WorkflowStageExecution, stage: dict[str, Any]) -> None:
    row.status = "running"
    row.started_at = utcnow()
    row.attempt = (row.attempt or 1)


def _finish_stage(db: Session, row: WorkflowStageExecution, status: str, error: str | None = None) -> None:
    row.status = status
    row.finished_at = utcnow()
    row.duration_ms = int((row.finished_at - row.started_at).total_seconds() * 1000) if row.started_at else None
    row.error = error


def _ensure_asset(db: Session, project: Project, result, content: ContentItem, user: User) -> str | None:
    from ..models import MediaAsset

    if not result.output_path:
        return None
    existing = db.scalar(select(MediaAsset).where(MediaAsset.storage_path == result.output_path))
    if existing:
        return str(existing.id)
    asset = MediaAsset(
        org_id=project.org_id, project_id=project.id, kind="video", file_name=result.output_path.rsplit("/", 1)[-1],
        mime_type="video/mp4", storage_path=result.output_path, sha256=result.render_hash,
        verification_status="verified", license="self-generated", created_by=user.id,
    )
    db.add(asset)
    db.flush()
    return str(asset.id)


def _create_content_version(db: Session, content: ContentItem, user: User) -> ContentVersion | None:
    version = content.current_version + 1
    cv = ContentVersion(content_id=content.id, version=version, status="DRAFT", created_by=user.id, changed_fields=["regeneration"])
    db.add(cv)
    db.flush()
    return cv


def _finish_stage_stub(*args, **kwargs):
    return None

@router.get("/api/workflow-executions/{execution_id}")
def get_execution(execution_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    execution = db.get(WorkflowExecution, uuid.UUID(execution_id))
    if execution is None:
        raise HTTPException(status_code=404, detail={"code": "execution_not_found"})
    wf = db.get(Workflow, execution.workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "viewer")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    stages = db.scalars(
        select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == execution.id).order_by(WorkflowStageExecution.order_index)
    ).all()
    return {"execution": _execution_out(execution), "stages": [
        {"key": s.stage_key, "name": s.stage_name, "status": s.status, "attempt": s.attempt,
         "started_at": s.started_at, "finished_at": s.finished_at, "duration_ms": s.duration_ms,
         "error": s.error, "input": s.input_data, "output": s.output_data}
        for s in stages
    ]}


@router.post("/api/workflow-executions/{execution_id}/retry-failed")
def retry_failed(execution_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    execution = db.get(WorkflowExecution, uuid.UUID(execution_id))
    if execution is None:
        raise HTTPException(status_code=404, detail={"code": "execution_not_found"})
    wf = db.get(Workflow, execution.workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    failed = [s for s in db.scalars(select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == execution.id)).all() if s.status == "failed"]
    if not failed:
        raise HTTPException(status_code=400, detail={"code": "no_failed_stages"})
    content = db.get(ContentItem, execution.content_id) if execution.content_id else None
    current = db.scalar(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == wf.id, WorkflowVersion.version == wf.current_version)
    )
    stages = [s for s in ((current.stages if current else []) or []) if s.get("enabled", True)]
    new = WorkflowExecution(workflow_id=wf.id, workflow_version=wf.current_version, status="running",
                            trigger_type="retry", triggered_by=user.id, content_id=execution.content_id)
    db.add(new)
    db.flush()
    for i, s in enumerate(stages):
        db.add(WorkflowStageExecution(
            execution_id=new.id, order_index=i, stage_key=s.get("key"), stage_name=s.get("name"),
            status="pending",
        ))
    db.flush()
    result = _run_stages(db, new, db.get(Project, wf.project_id), content, stages, user, request)
    new.status = result["status"]
    new.finished_at = utcnow()
    new.duration_ms = result.get("duration_ms")
    db.commit()
    return {"ok": True, "execution_id": str(new.id), "status": new.status}


@router.post("/api/workflow-executions/{execution_id}/cancel")
def cancel_execution(execution_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    execution = db.get(WorkflowExecution, uuid.UUID(execution_id))
    if execution is None:
        raise HTTPException(status_code=404, detail={"code": "execution_not_found"})
    wf = db.get(Workflow, execution.workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    if execution.status not in ("queued", "running"):
        raise HTTPException(status_code=400, detail={"code": "not_cancellable"})
    execution.status = "cancelled"
    execution.finished_at = utcnow()
    for s in db.scalars(select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == execution.id)).all():
        if s.status in ("pending", "running"):
            s.status = "cancelled"
            s.finished_at = utcnow()
    audit(db, user, "workflow.execution_cancel", "workflow_execution", execution.id, str(wf.project_id), {}, request)
    db.commit()
    return {"ok": True, "status": execution.status}


@router.post("/api/workflows/{workflow_id}/executions/{execution_id}/resume")
def resume_execution(workflow_id: str, execution_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    e = db.get(WorkflowExecution, uuid.UUID(execution_id))
    if e is None or str(e.workflow_id) != workflow_id:
        raise HTTPException(status_code=404, detail={"code": "execution_not_found"})
    wf = db.get(Workflow, e.workflow_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(wf.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    if e.status not in ("awaiting_approval", "paused"):
        raise HTTPException(status_code=400, detail={"code": "not_paused", "message": "Only paused executions can be resumed"})
    content = db.get(ContentItem, e.content_id) if e.content_id else None
    if content is None:
        raise HTTPException(status_code=400, detail={"code": "content_not_found"})
    version = _version_or_404(db, wf.id, e.workflow_version)
    all_stages = [s for s in (version.stages or []) if s.get("enabled", True)]
    waiting = db.scalar(
        select(WorkflowStageExecution).where(WorkflowStageExecution.execution_id == e.id, WorkflowStageExecution.status == "waiting")
        .order_by(WorkflowStageExecution.order_index).limit(1)
    )
    if waiting is None:
        raise HTTPException(status_code=400, detail={"code": "no_waiting_stage"})
    current_video = db.scalar(
        select(VideoVersion).where(VideoVersion.content_id == content.id)
        .order_by(VideoVersion.version.desc()).limit(1)
    )
    approval = _valid_approval(db, content, current_video)
    if approval is None:
        raise HTTPException(status_code=409, detail={"code": "approval_required",
            "message": "Approve the current video version before resuming"})
    result = _run_stages(db, e, db.get(Project, wf.project_id), content, all_stages, user, request,
                        start_index=waiting.order_index, approval=approval)
    e.status = result["status"]
    e.current_stage = result.get("current_stage")
    e.error = result.get("error")
    e.duration_ms = result.get("duration_ms")
    e.finished_at = None if result.get("paused") else utcnow()
    db.commit()
    return {"execution_id": str(e.id), "status": e.status, "current_stage": e.current_stage,
            "paused": bool(result.get("paused"))}


# helper imports used above
from sqlalchemy import func  # noqa: E402
