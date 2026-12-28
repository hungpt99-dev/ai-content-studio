"""Content scheduler.

Schedules live on ContentItem.scheduled_at. The scheduler enqueues renders for
scheduled content without a video and queues publishing for approved videos with
a default assigned account. It never deletes or mutates user content; it only
enqueues jobs and records work in the audit log via the caller.
"""
from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select

from ..models import (
    ContentItem,
    ContentVersion,
    ProjectSocialAccount,
    PublishingJob,
    RenderJob,
    User,
    utcnow,
)
from .render_queue import enqueue_render


def _current_video(db, content: ContentItem):
    from ..models import VideoVersion

    return db.scalar(select(VideoVersion).where(VideoVersion.content_id == content.id)
                     .order_by(VideoVersion.version.desc()).limit(1))


def _has_active_render(db, content_id: uuid.UUID) -> bool:
    return db.scalar(select(RenderJob.id).where(RenderJob.content_id == content_id,
                                              RenderJob.status.in_(("queued", "running")))) is not None


def _default_account(db, project_id: uuid.UUID):
    return db.scalar(
        select(ProjectSocialAccount)
        .where(ProjectSocialAccount.project_id == project_id, ProjectSocialAccount.is_default.is_(True))
        .order_by(ProjectSocialAccount.id)
        .limit(1)
    )


def _valid_approval(db, content: ContentItem, video) -> bool:
    from ..models import ApprovalRecord

    return db.scalar(
        select(ApprovalRecord.id).where(
            ApprovalRecord.content_id == content.id,
            ApprovalRecord.video_version_id == video.id,
            ApprovalRecord.decision == "approved",
            ApprovalRecord.invalidated_at.is_(None),
        ).limit(1)
    ) is not None


def process_due_content(db, limit: int = 25, system_user: User | None = None) -> dict[str, Any]:
    now = utcnow()
    due = db.scalars(
        select(ContentItem)
        .where(ContentItem.scheduled_at.isnot(None), ContentItem.scheduled_at <= now)
        .where(ContentItem.status.notin_(["PUBLISHED", "ARCHIVED"]))
        .order_by(ContentItem.scheduled_at.asc())
        .limit(limit)
    ).all()

    rendered = queued_publish = skipped = 0
    errors: list[str] = []
    for content in due:
        try:
            video = _current_video(db, content)
            if video is None:
                if _has_active_render(db, content.id):
                    skipped += 1
                    continue
                enqueue_render(db, content.id, scope="full", max_attempts=3)
                rendered += 1
                continue
            assignment = _default_account(db, content.project_id)
            if assignment is None:
                skipped += 1
                continue
            if not _valid_approval(db, content, video):
                skipped += 1
                continue
            active = db.scalar(
                select(PublishingJob.id).where(PublishingJob.content_id == content.id,
                                              PublishingJob.status.in_(("queued", "publishing", "retrying")))
            )
            if active is not None:
                skipped += 1
                continue
            db.add(PublishingJob(
                project_id=content.project_id,
                content_id=content.id,
                video_version_id=video.id,
                approval_record_id=None,
                social_account_id=assignment.account_id,
                platform=assignment.account.platform,
                status="queued",
                scheduled_at=now,
            ))
            queued_publish += 1
        except Exception as exc:  # noqa: BLE001 - one bad item must not stop the batch
            errors.append(f"{content.id}: {exc}")
            skipped += 1
    db.commit()
    return {"scanned": len(due), "rendered": rendered, "queued_publish": queued_publish,
            "skipped": skipped, "errors": errors[:20]}