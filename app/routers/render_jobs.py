"""Render job API: enqueue/list/inspect/cancel persistent renders.

The API does not block on rendering. It creates a ``render_jobs`` row and returns
its id/status; the render worker claims and executes it, writing video/content
versions and invalidating approvals on success.
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import get_db
from ..deps import current_user
from ..models import ContentItem, ContentVersion, RenderJob, VideoVersion, utcnow
from ..services.render_queue import (
    RENDER_SCOPES,
    QueueError,
    cancel_render,
    enqueue_render,
)

router = APIRouter(prefix="/api/render-jobs", tags=["render"])


class RenderJobIn(BaseModel):
    content_id: uuid.UUID
    content_version_id: uuid.UUID | None = None
    scope: str = Field(default="full", pattern=f"^({'|'.join(sorted(RENDER_SCOPES))})$")
    operations: dict[str, Any] = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)


class CancelIn(BaseModel):
    reason: str | None = None


def _content_or_404(db, content_id: uuid.UUID, user, min_role: str = "editor") -> ContentItem:
    from .content import _get_content

    return _get_content(db, str(content_id), user, min_role=min_role)


def _job_or_404(db, job_id: uuid.UUID) -> RenderJob:
    job = db.get(RenderJob, job_id)
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "render_job_not_found"})
    return job


@router.post("")
def create_render_job(body: RenderJobIn, request: Request, user=Depends(current_user), db=Depends(get_db)):
    content = _content_or_404(db, body.content_id, user, min_role="editor")
    if body.scope not in RENDER_SCOPES:
        raise HTTPException(status_code=400, detail={"code": "invalid_scope", "allowed": sorted(RENDER_SCOPES)})
    job = enqueue_render(
        db,
        content.id,
        body.content_version_id,
        scope=body.scope,
        operations=body.operations,
        max_attempts=body.max_attempts,
    )
    return {
        "id": str(job.id),
        "status": job.status,
        "scope": job.scope,
        "content_version_id": str(job.content_version_id),
        "queued_at": job.queued_at.isoformat() if job.queued_at else None,
        "message": "render queued",
    }


@router.get("")
def list_render_jobs(
    content_id: uuid.UUID | None = None,
    limit: int = 50,
    user=Depends(current_user),
    db=Depends(get_db),
):
    limit = max(1, min(200, limit))
    stmt = select(RenderJob).order_by(RenderJob.queued_at.desc()).limit(limit)
    if content_id is not None:
        stmt = stmt.where(RenderJob.content_id == content_id)
    jobs = db.scalars(stmt).all()
    return [
        {
            "id": str(j.id),
            "content_id": str(j.content_id),
            "content_version_id": str(j.content_version_id) if j.content_version_id else None,
            "scope": j.scope,
            "status": j.status,
            "qc_status": j.qc_status,
            "attempt": j.attempt,
            "max_attempts": j.max_attempts,
            "progress": j.progress,
            "error": j.error,
            "queued_at": j.queued_at.isoformat() if j.queued_at else None,
            "finished_at": j.finished_at.isoformat() if j.finished_at else None,
        }
        for j in jobs
    ]


@router.get("/{job_id}")
def get_render_job(job_id: uuid.UUID, user=Depends(current_user), db=Depends(get_db)):
    job = _job_or_404(db, job_id)
    videos = db.scalars(
        select(VideoVersion).where(VideoVersion.render_job_id == job.id).order_by(VideoVersion.created_at.desc())
    ).all()
    return {
        "id": str(job.id),
        "content_id": str(job.content_id),
        "content_version_id": str(job.content_version_id) if job.content_version_id else None,
        "scope": job.scope,
        "operations": job.operations or {},
        "status": job.status,
        "qc_status": job.qc_status,
        "qc_report": job.qc_report or {},
        "attempt": job.attempt,
        "max_attempts": job.max_attempts,
        "progress": job.progress,
        "worker_id": job.worker_id,
        "heartbeat_at": job.heartbeat_at.isoformat() if job.heartbeat_at else None,
        "error": job.error,
        "output_path": job.output_path,
        "render_hash": job.render_hash,
        "duration_seconds": job.duration_seconds,
        "width": job.width,
        "height": job.height,
        "queued_at": job.queued_at.isoformat() if job.queued_at else None,
        "started_at": job.started_at.isoformat() if job.started_at else None,
        "finished_at": job.finished_at.isoformat() if job.finished_at else None,
        "videos": [{"id": str(v.id), "version": v.version, "status": v.status, "render_hash": v.render_hash} for v in videos],
    }


@router.post("/{job_id}/cancel")
def cancel_render_job(job_id: uuid.UUID, body: CancelIn | None = None, user=Depends(current_user), db=Depends(get_db)):
    job = _job_or_404(db, job_id)
    try:
        updated = cancel_render(db, job.id)
    except QueueError as exc:
        raise HTTPException(status_code=409, detail={"code": str(exc)}) from exc
    return {"id": str(updated.id), "status": updated.status, "error": updated.error}