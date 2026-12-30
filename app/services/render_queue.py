"""Persistent render job queue: enqueue, claim, heartbeat, complete, retry, cancel.

Jobs are rows in ``render_jobs``. Workers claim with SELECT ... FOR UPDATE SKIP
LOCKED (PostgreSQL) so multiple workers never process the same job. The worker
owns rendering; this module owns lifecycle transitions and the video/content
version bookkeeping that follows a successful render.
"""
from __future__ import annotations

import os
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

from sqlalchemy import func, or_, select, update
from sqlalchemy.orm import Session

from ..models import (
    ApprovalRecord,
    ContentItem,
    ContentVersion,
    RenderJob,
    VideoVersion,
    utcnow,
)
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
    return int(
        db.scalar(
            select(func.max(VideoVersion.version)).where(VideoVersion.content_id == content_id)
        ) or 0
    ) + 1


def _record_render_costs(
    db: Session,
    job: RenderJob,
    video: VideoVersion,
    content_id: uuid.UUID,
    production_job_id: uuid.UUID | None,
    test_run_id: uuid.UUID | None,
) -> None:
    """Persist render and storage cost events and rebuild the content summary."""
    content = db.get(ContentItem, content_id)
    org_id = content.org_id if content is not None else None
    project_id = content.project_id if content is not None else None
    render_estimate = cost_service.estimate_render_cost(
        db, job.duration_seconds or 5, job.width or 1080, job.height or 1920, org_id=org_id
    )
    cost_service.record_cost_event(
        db,
        idempotency_key=f"render-cost:{job.id}",
        project_id=project_id,
        stage="rendering",
        provider="studio-renderer",
        model_service=job.template or "hyperframes",
        usage_quantity=float(job.duration_seconds or 0),
        unit="second",
        unit_price=0,
        currency="USD",
        amount_original=render_estimate.get("amount_usd"),
        content_id=content_id,
        production_job_id=production_job_id,
        video_version_id=video.id,
        render_job_id=job.id,
        test_run_id=test_run_id,
        status="estimated",
        is_estimated=True,
        source="pricing_calculated" if render_estimate.get("source") == "pricing_calculated" else "calculated",
        event_metadata={"basis": render_estimate.get("basis"), "renderer": "bundled"},
    )
    filesize = 0.0
    try:
        filesize = os.path.getsize(job.output_path) if job.output_path else 0.0
    except OSError:
        pass
    gb_month = max(0.0, filesize / (1024 ** 3))
    storage_price, _ = cost_service._pricing_amount(
        db, provider="studio-renderer", service="storage", pricing_type="storage",
        usage_quantity=gb_month, unit="gb_month", org_id=org_id,
    )
    if storage_price is not None:
        cost_service.record_cost_event(
            db,
            idempotency_key=f"storage-cost:{job.id}",
            project_id=project_id,
            stage="storage",
            provider="studio-renderer",
            model_service="storage",
            usage_quantity=round(gb_month, 9),
            unit="gb_month",
            unit_price=0,
            currency="USD",
            amount_original=storage_price,
            content_id=content_id,
            production_job_id=production_job_id,
            video_version_id=video.id,
            render_job_id=job.id,
            test_run_id=test_run_id,
            status="estimated",
            is_estimated=True,
            source="pricing_calculated",
        )
    cost_service.rebuild_content_summary(db, content_id)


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
    source_version = db.get(ContentVersion, job.content_version_id)
    if source_version is None:
        raise QueueError("content_version_missing")
    target_version = new_content_version
    if target_version is None:
        # Retries and regenerations must never reuse an existing content version.
        max_existing = db.scalar(
            select(func.max(ContentVersion.version)).where(ContentVersion.content_id == source_version.content_id)
        ) or 0
        target_version = ContentVersion(
            content_id=source_version.content_id,
            version=max((source_version.version or 1) + 1, int(max_existing) + 1),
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
    if job.test_run_id:
        from ..services.test_studio import finalize_rendered_test_run
        finalize_rendered_test_run(db, job, video)
    else:
        _record_render_costs(db, job, video, source_version.content_id, job.production_job_id, None)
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
        if job.test_run_id:
            from ..models import TestRun

            run = db.get(TestRun, job.test_run_id)
            if run is not None and run.status == "running":
                run.status = "failed"
                run.error = f"render_failed: {error[:500]}"
    db.commit()
    db.refresh(job)
    return job