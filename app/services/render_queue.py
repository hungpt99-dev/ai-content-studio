"""Persistent render job queue: enqueue, claim, heartbeat, complete, retry, cancel.

Jobs are rows in ``render_jobs``. Workers claim with SELECT ... FOR UPDATE SKIP
LOCKED (PostgreSQL) so multiple workers never process the same job. The worker
owns rendering; this module owns lifecycle transitions and the video/content
version bookkeeping that follows a successful render.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..models import (
    ApprovalRecord,
    ContentItem,
    ContentVersion,
    RenderJob,
    VideoVersion,
    utcnow,
)
from .cost import record_cost
from .integrations import IntegrationError, render_video

RENDER_SCOPES = {"full", "video", "hook", "scene", "verdict", "cta", "narration"}
RUNNING = {"queued", "running"}


class QueueError(Exception):
    """Raised for invalid queue operations; API maps it to 400/409."""


def enqueue_render(
    db: Session,
    content_id: uuid.UUID,
    content_version_id: uuid.UUID | None = None,
    scope: str = "full",
    operations: dict[str, Any] | None = None,
    production_job_id: uuid.UUID | None = None,
    max_attempts: int = 3,
) -> RenderJob:
    """Create a queued render job, or return the active job for the same content."""
    if scope not in RENDER_SCOPES:
        raise QueueError(f"invalid_scope: {scope}")
    active = db.scalar(
        select(RenderJob)
        .where(RenderJob.content_id == content_id, RenderJob.status.in_(RUNNING))
        .order_by(RenderJob.queued_at.desc())
        .limit(1)
    )
    if active is not None:
        return active
    if content_version_id is None:
        content_version_id = db.scalar(
            select(ContentVersion.id)
            .where(ContentVersion.content_id == content_id)
            .order_by(ContentVersion.version.desc())
            .limit(1)
        )
    if content_version_id is None:
        raise QueueError("content_version_missing")
    job = RenderJob(
        content_id=content_id,
        content_version_id=content_version_id,
        production_job_id=production_job_id,
        scope=scope,
        operations=operations or {},
        status="queued",
        qc_status="not_run",
        max_attempts=max(1, int(max_attempts)),
        queued_at=utcnow(),
    )
    db.add(job)
    db.commit()
    db.refresh(job)
    return job


def claim_next_render_job(db: Session, worker_id: str) -> RenderJob | None:
    """Atomically claim the next due job, or return None. PostgreSQL only."""
    now = utcnow()
    job = db.scalar(
        select(RenderJob)
        .where(
            RenderJob.status == "queued",
            or_(RenderJob.next_attempt_at.is_(None), RenderJob.next_attempt_at <= now),
        )
        .order_by(RenderJob.queued_at.asc())
        .limit(1)
        .with_for_update(skip_locked=True)
    )
    if job is None:
        return None
    job.status = "running"
    job.started_at = now
    job.heartbeat_at = now
    job.worker_id = worker_id
    job.attempt = (job.attempt or 1) + 1
    db.commit()
    db.refresh(job)
    return job


def heartbeat_render(db: Session, job_id: uuid.UUID, worker_id: str, progress: int | None = None) -> bool:
    job = db.get(RenderJob, job_id)
    if job is None or job.status != "running" or job.worker_id != worker_id:
        return False
    job.heartbeat_at = utcnow()
    if progress is not None:
        job.progress = max(0, min(100, int(progress)))
    db.commit()
    return True


def cancel_render(db: Session, job_id: uuid.UUID, worker_id: str | None = None) -> RenderJob:
    """Mark a queued job cancelled; a running job is flagged for the worker to stop."""
    job = db.get(RenderJob, job_id)
    if job is None:
        raise QueueError("render_job_not_found")
    if job.status in ("succeeded", "failed", "cancelled"):
        raise QueueError(f"render_job_not_cancellable: {job.status}")
    if job.status == "queued":
        job.status = "cancelled"
        job.finished_at = utcnow()
    else:
        job.operations = {**(job.operations or {}), "_cancel_requested": True}
    db.commit()
    return job


def _invalidate_approvals(db: Session, content_id: uuid.UUID, reason: str) -> int:
    rows = db.execute(
        update(ApprovalRecord)
        .where(ApprovalRecord.content_id == content_id, ApprovalRecord.invalidated_at.is_(None))
        .values(invalidated_at=utcnow(), invalidation_reason=reason)
    )
    return rows.rowcount or 0


def _next_video_version(db: Session, content_id: uuid.UUID) -> int:
    return int(db.scalar(select(func.max(VideoVersion.version).where(VideoVersion.content_id == content_id))) or 0) + 1


def complete_render(
    db: Session,
    job: RenderJob,
    worker_id: str,
    result,
    *,
    new_content_version: ContentVersion | None = None,
) -> VideoVersion:
    """Persist a successful render and its video/content version; invalidate approvals."""
    now = utcnow()
    job.status = "succeeded"
    job.qc_status = "passed" if result.qc_pass else "failed"
    job.qc_report = result.raw.get("qc") or {}
    job.error = None
    job.output_path = result.output_path
    job.render_hash = result.render_hash
    job.duration_seconds = result.duration_seconds
    job.width = result.width
    job.height = result.height
    job.progress = 100
    job.heartbeat_at = now
    job.finished_at = now
    record_cost(job, result)

    source_version = db.get(ContentVersion, job.content_version_id)
    if source_version is None:
        raise QueueError("content_version_missing")
    target_version = new_content_version
    if target_version is None:
        target_version = ContentVersion(
            content_id=source_version.content_id,
            version=(source_version.version or 1) + 1,
            status="READY_FOR_REVIEW",
            script=source_version.script,
            storyboard=source_version.storyboard,
            research=source_version.research,
            assets=source_version.assets,
            render_hash=result.render_hash,
            render_status="rendered",
            qc_status=job.qc_status,
            qc_report=job.qc_report,
            changed_fields=[job.scope],
        )
        db.add(target_version)
        db.flush()
        content = db.get(ContentItem, source_version.content_id)
        if content is not None:
            content.current_version = target_version.version
            content.status = "READY_FOR_REVIEW"

    video = VideoVersion(
        content_id=target_version.content_id,
        content_version_id=target_version.id,
        version=_next_video_version(db, target_version.content_id),
        render_job_id=job.id,
        storage_path=result.output_path,
        width=result.width,
        height=result.height,
        duration_seconds=result.duration_seconds,
        render_hash=result.render_hash,
        template_version="1.0.0",
        status="ready",
    )
    db.add(video)
    invalidated = _invalidate_approvals(db, target_version.content_id, "rendered")
    db.commit()
    db.refresh(video)
    job.invalidated_approvals = invalidated  # type: ignore[attr-defined]
    return video


def fail_render(
    db: Session,
    job: RenderJob,
    worker_id: str,
    error: str,
    *,
    retryable: bool = True,
) -> RenderJob:
    """Fail a job; queue a retry with backoff while attempts remain."""
    now = utcnow()
    job.heartbeat_at = now
    job.error = error[:4000]
    if retryable and job.attempt < job.max_attempts:
        job.status = "queued"
        job.next_attempt_at = now + timedelta(seconds=min(300, 2 ** min(job.attempt, 9)))
        job.progress = 0
    else:
        job.status = "failed"
        job.finished_at = now
        job.next_attempt_at = None
    db.commit()
    db.refresh(job)
    return job