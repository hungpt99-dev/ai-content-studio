"""Versioned read/write API surface.

Stable paths under /api/v1. Authentication uses the same session as the web app
(httpOnly cookie). For machine-to-machine use, prefer the MCP endpoint or a
dedicated API-key layer (not bundled in this revision).
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select

from ..db import get_db
from ..models import (
    ContentItem,
    ContentVersion,
    Project,
    ProjectMember,
    PublishingJob,
    RenderJob,
    User,
    VideoVersion,
)
from ..deps import current_user, require_project_role
from ..services.render_queue import enqueue_render

router = APIRouter(prefix="/api/v1", tags=["v1"])


class RenderIn(BaseModel):
    scope: str = "full"
    content_version_id: uuid.UUID | None = None
    operations: dict[str, Any] = {}
    max_attempts: int = 3


def _require_project(db, user: User, project_id: uuid.UUID, min_role: str = "viewer"):
    try:
        project, _ = require_project_role(db, user, str(project_id), min_role)
    except LookupError:
        raise HTTPException(404, {"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(403, {"code": "project_access_denied"})
    return project


@router.get("/projects")
def list_projects(user: User = Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(ProjectMember).where(ProjectMember.user_id == user.id)).all()
    projects = list(db.scalars(select(Project).where(Project.id.in_([r.project_id for r in rows])))) if rows else []
    return {"items": [{"id": str(p.id), "name": p.name, "slug": p.slug, "status": p.status} for p in projects]}


@router.get("/projects/{project_id}/content")
def list_content(project_id: uuid.UUID, limit: int = 50, user: User = Depends(current_user), db=Depends(get_db)):
    _require_project(db, user, project_id, "viewer")
    rows = db.scalars(select(ContentItem).where(ContentItem.project_id == project_id)
                     .order_by(ContentItem.created_at.desc()).limit(max(1, min(200, limit)))).all()
    return {"items": [{"id": str(c.id), "title": c.title, "status": c.status,
                      "current_version": c.current_version, "scheduled_at": c.scheduled_at} for c in rows]}


@router.get("/content/{content_id}")
def get_content(content_id: uuid.UUID, user: User = Depends(current_user), db=Depends(get_db)):
    content = db.get(ContentItem, content_id)
    if content is None:
        raise HTTPException(404, {"code": "content_not_found"})
    _require_project(db, user, content.project_id, "viewer")
    versions = db.scalars(select(ContentVersion).where(ContentVersion.content_id == content.id)
                         .order_by(ContentVersion.version.desc())).all()
    videos = db.scalars(select(VideoVersion).where(VideoVersion.content_id == content.id)
                       .order_by(VideoVersion.version.desc())).all()
    return {"id": str(content.id), "title": content.title, "status": content.status,
            "current_version": content.current_version, "project_id": str(content.project_id),
            "versions": [{"id": str(v.id), "version": v.version, "status": v.status,
                         "render_status": v.render_status, "qc_status": v.qc_status} for v in versions],
            "videos": [{"id": str(v.id), "version": v.version, "status": v.status,
                        "render_hash": v.render_hash} for v in videos]}


@router.get("/render-jobs/{job_id}")
def get_render_job(job_id: uuid.UUID, user: User = Depends(current_user), db=Depends(get_db)):
    job = db.get(RenderJob, job_id)
    if job is None:
        raise HTTPException(404, {"code": "render_job_not_found"})
    content = db.get(ContentItem, job.content_id)
    if content is None:
        raise HTTPException(404, {"code": "content_not_found"})
    _require_project(db, user, content.project_id, "viewer")
    return {"id": str(job.id), "status": job.status, "scope": job.scope, "attempt": job.attempt,
            "max_attempts": job.max_attempts, "progress": job.progress, "error": job.error,
            "output_path": job.output_path, "render_hash": job.render_hash,
            "cost_usd": job.cost_usd, "created_at": job.created_at, "finished_at": job.finished_at}


@router.post("/content/{content_id}/render")
def queue_render(content_id: uuid.UUID, body: RenderIn, user: User = Depends(current_user), db=Depends(get_db)):
    content = db.get(ContentItem, content_id)
    if content is None:
        raise HTTPException(404, {"code": "content_not_found"})
    _require_project(db, user, content.project_id, "editor")
    job = enqueue_render(db, content.id, body.content_version_id, scope=body.scope,
                         operations=body.operations, max_attempts=body.max_attempts)
    return {"id": str(job.id), "status": job.status, "scope": job.scope}


@router.get("/publishing/{job_id}")
def get_publishing_job(job_id: uuid.UUID, user: User = Depends(current_user), db=Depends(get_db)):
    job = db.get(PublishingJob, job_id)
    if job is None:
        raise HTTPException(404, {"code": "publishing_job_not_found"})
    content = db.get(ContentItem, job.content_id)
    if content is None:
        raise HTTPException(404, {"code": "content_not_found"})
    _require_project(db, user, content.project_id, "viewer")
    return {"id": str(job.id), "status": job.status, "platform": job.platform,
            "external_post_id": job.external_post_id, "external_url": job.external_url,
            "error": job.error, "published_at": job.published_at}