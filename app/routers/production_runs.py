"""Production runs orchestrated by n8n.

The app does not run the production steps. It creates a run, calls the n8n webhook, and
applies signed callbacks. Approval and publish decisions are Studio-side actions; callbacks
cannot bypass them.
"""
from __future__ import annotations

import json
import uuid
from collections import defaultdict
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import audit, current_user, require_project_role
from ..models import ContentItem, Project, ProjectMember, StyleTemplate, Template, User
from ..config import STUDIO_CALLBACK_BASE_URL
from ..services.n8n_runs import (
    RunError,
    notify_resume,
    apply_callback,
    approve_run,
    cancel_run,
    create_run,
    retry_run,
    run_out,
    verify_callback,
    _version_number,
)
from ..db import get_db

router = APIRouter(tags=["production-runs"])


class CreateRunIn(BaseModel):
    project_id: str
    content_id: str
    template_id: str | None = None
    template_version: str = "1.0.0"
    topic: str | None = None
    assets: list[Any] = Field(default_factory=list)
    idempotency_key: str | None = None


class DecisionIn(BaseModel):
    decision: str
    notes: str | None = None


def _visible_project_ids(db: Session, user: User) -> set[uuid.UUID] | None:
    if user.global_role in ("owner", "admin"):
        return None
    return set(db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all())


def _uuid(value: str) -> bool:
    try:
        uuid.UUID(value)
        return True
    except ValueError:
        return False


@router.get("/api/production/runs")
def list_runs(project_id: str | None = None, status: str | None = None,
              limit: int = 50, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..models_runs import ProductionRun

    visible = _visible_project_ids(db, user)
    stmt = select(ProductionRun).order_by(ProductionRun.created_at.desc()).limit(max(1, min(limit, 200)))
    if visible is not None:
        stmt = stmt.where(ProductionRun.project_id.in_(visible))
    if project_id:
        try:
            require_project_role(db, user, project_id, "viewer")
        except LookupError:
            raise HTTPException(status_code=404, detail={"code": "project_not_found"})
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
        stmt = stmt.where(ProductionRun.project_id == uuid.UUID(project_id))
    if status:
        stmt = stmt.where(ProductionRun.status == status)
    rows = db.execute(stmt).scalars().all()
    items = []
    if rows:
        step_rows = db.scalars(
            select(ProductionRunStep).where(ProductionRunStep.run_id.in_([r.id for r in rows]))
        ).all()
        by_run: dict = defaultdict(list)
        for s in step_rows:
            by_run[s.run_id].append(s)
        items = [_summary(r, by_run.get(r.id, [])) for r in rows]
    return {"items": items, "total": len(rows)}


def _summary(run, steps) -> dict[str, Any]:
    return {
        "id": str(run.id), "status": run.status, "attempt": run.attempt,
        "content_id": str(run.content_id), "project_id": str(run.project_id),
        "template_version": run.template_version, "current_step": run.current_step,
        "error": run.error, "n8n_execution_id": run.n8n_execution_id,
        "workflow_id": run.n8n_workflow_id,
        "workflow_name": run.n8n_workflow_name or "Top 5 Review",
        "workflow_version": _version_number(run.n8n_workflow_version),
        "cost_estimated_usd": float(run.cost_estimated_usd or 0),
        "cost_actual_usd": float(run.cost_actual_usd or 0),
        "cost_usd": float(run.cost_actual_usd or 0),
        "duration_ms": sum(int(s.duration_ms or 0) for s in steps),
        "queued_at": run.queued_at.isoformat() if run.queued_at else None,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
    }


@router.post("/api/production/runs", status_code=202)
def start_run(body: CreateRunIn, request: Request, user: User = Depends(current_user),
              db: Session = Depends(get_db)):
    try:
        project, _ = require_project_role(db, user, body.project_id, "editor")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    content = db.get(ContentItem, uuid.UUID(body.content_id)) if _uuid(body.content_id) else None
    if content is None or content.project_id != project.id:
        raise HTTPException(status_code=400, detail={"code": "content_not_in_project"})
    template_version = body.template_version
    if body.template_id:
        tid = uuid.UUID(body.template_id) if _uuid(body.template_id) else None
        template = db.get(Template, tid) if tid else None
        style_template = db.get(StyleTemplate, tid) if tid and template is None else None
        if template is None and style_template is None:
            raise HTTPException(status_code=404, detail={"code": "template_not_found"})
        if style_template is not None:
            template_version = style_template.current_version or template_version
    token = uuid.uuid4().hex + uuid.uuid4().hex
    callback_url = STUDIO_CALLBACK_BASE_URL.rstrip("/") + f"/api/n8n/callbacks/{token}"
    try:
        run = create_run(
            db=db, project=project, content=content, user=user,
            template_id=body.template_id, template_version=template_version,
            topic=body.topic, assets=body.assets, idempotency_key=body.idempotency_key,
            callback_url=callback_url, callback_token=token,
        )
    except RunError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})
    db.flush()
    return {"run": run_out(db, run), "callback_url": callback_url}


@router.get("/api/production/runs/{run_id}")
def get_run(run_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..models_runs import ProductionRun

    if not _uuid(run_id):
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    run = db.get(ProductionRun, uuid.UUID(run_id))
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    if user.global_role not in ("owner", "admin"):
        member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == run.project_id,
                                                      ProjectMember.user_id == user.id))
        if member is None:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return run_out(db, run)


@router.post("/api/production/runs/{run_id}/decision")
def decide(run_id: str, body: DecisionIn, request: Request, user: User = Depends(current_user),
           db: Session = Depends(get_db)):
    from ..models_runs import ProductionRun

    if not _uuid(run_id):
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    run = db.get(ProductionRun, uuid.UUID(run_id))
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    if user.global_role not in ("owner", "admin"):
        member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == run.project_id,
                                                      ProjectMember.user_id == user.id))
        if member is None or (member.project_role or "viewer") not in {"reviewer", "editor", "manager", "owner", "admin"}:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    if run.requested_by == user.id:
        raise HTTPException(status_code=403, detail={"code": "self_approval_not_allowed"})
    try:
        record = approve_run(db, run, user, body.decision, body.notes)
    except RunError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})
    audit(db, user, f"production.run_{body.decision}", "production_run", str(run.id), str(run.project_id),
          {"approval_id": str(record.id), "video_version_id": str(record.video_version_id)}, request)
    db.commit()
    return {"ok": True, "approval_id": str(record.id), "n8n_resume": notify_resume(run, user, body.decision, body.notes),
            "run": run_out(db, run)}


@router.post("/api/production/runs/{run_id}/retry")
def retry(run_id: str, request: Request, user: User = Depends(current_user),
         db: Session = Depends(get_db)):
    from ..models_runs import ProductionRun

    if not _uuid(run_id):
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    run = db.get(ProductionRun, uuid.UUID(run_id))
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    try:
        project, _ = require_project_role(db, user, str(run.project_id), "manager")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    callback_url = str(request.base_url).rstrip("/") + f"/api/n8n/callbacks/{run.callback_token}"
    try:
        new_run = retry_run(db, run, user, callback_url=callback_url)
    except RunError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})
    audit(db, user, "production.run_retry", "production_run", str(new_run.id), str(run.project_id),
          {"parent_run_id": str(run.id)}, request)
    db.commit()
    return {"run": run_out(db, new_run)}


@router.post("/api/production/runs/{run_id}/cancel")
def cancel(run_id: str, request: Request, user: User = Depends(current_user),
          db: Session = Depends(get_db)):
    from ..models_runs import ProductionRun

    if not _uuid(run_id):
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    run = db.get(ProductionRun, uuid.UUID(run_id))
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "run_not_found"})
    try:
        project, _ = require_project_role(db, user, str(run.project_id), "manager")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    try:
        updated = cancel_run(db, run, user)
    except RunError as exc:
        raise HTTPException(status_code=exc.status, detail={"code": exc.code, "message": exc.message})
    audit(db, user, "production.run_cancel", "production_run", str(updated.id), str(run.project_id), {}, request)
    db.commit()
    return {"run": run_out(db, updated)}


@router.post("/api/n8n/callbacks/{token}")
async def n8n_callback(token: str, request: Request, db: Session = Depends(get_db)):
    """Public signed callback endpoint. No session/CSRF: the HMAC is the auth."""
    from ..models_runs import ProductionRun

    raw = await request.body()
    timestamp = request.headers.get("x-n8n-timestamp")
    signature = request.headers.get("x-n8n-signature")
    from ..config import N8N_CALLBACK_SECRET

    valid = verify_callback(N8N_CALLBACK_SECRET, timestamp, signature, raw)
    run = db.scalar(select(ProductionRun).where(ProductionRun.callback_token == token)) if N8N_CALLBACK_SECRET else None
    if run is None:
        raise HTTPException(status_code=404, detail={"code": "callback_run_not_found"})
    try:
        payload = json.loads(raw or b"{}")
    except json.JSONDecodeError:
        raise HTTPException(status_code=400, detail={"code": "invalid_json"})
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail={"code": "invalid_json"})
    ok, message = apply_callback(db, run, payload, delivery_id=str(payload.get("delivery_id") or uuid.uuid4()),
                               signature_valid=valid)
    if not valid:
        status = 401
    elif message == "duplicate_delivery" or (message and not message.startswith("callback_error")):
        status = 200
    else:
        status = 400
    return {"ok": status == 200, "duplicate": message == "duplicate_delivery", "message": message}
