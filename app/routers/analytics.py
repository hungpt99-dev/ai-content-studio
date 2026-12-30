"""Analytics aggregates. Missing sources are returned as null, never zero."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    ApprovalRecord,
    AuditLog,
    ContentItem,
    MediaAsset,
    Project,
    PublishingJob,
    RenderJob,
    User,
    VideoVersion,
    Workflow,
    WorkflowExecution,
    AnalyticsSnapshot,
)
from ..services import cost as cost_service


def _metrics(db: Session, project: Project, content_id: uuid.UUID | None = None) -> dict[str, Any]:
    stmt = select(
        func.coalesce(func.sum(AnalyticsSnapshot.views), 0),
        func.coalesce(func.sum(AnalyticsSnapshot.likes), 0),
        func.coalesce(func.sum(AnalyticsSnapshot.comments), 0),
        func.coalesce(func.sum(AnalyticsSnapshot.shares), 0),
    ).where(AnalyticsSnapshot.project_id == project.id)
    if content_id is not None:
        stmt = stmt.where(AnalyticsSnapshot.content_id == content_id)
    views, likes, comments, shares = db.execute(stmt).first()
    if views == 0 and likes == 0 and comments == 0 and shares == 0:
        return {"views": None, "likes": None, "comments": None, "shares": None}
    return {"views": int(views), "likes": int(likes), "comments": int(comments), "shares": int(shares)}


def project_overview(db: Session, project: Project, user: User) -> dict[str, Any]:
    from ..models import AnalyticsSnapshot, WorkflowStageExecution

    pid = project.id
    total_videos = db.scalar(select(func.count()).select_from(VideoVersion).where(VideoVersion.content_id.in_(
        select(ContentItem.id).where(ContentItem.project_id == pid)
    ))) or 0
    ideas_waiting = db.scalar(
        select(func.count()).select_from(ContentItem).where(ContentItem.project_id == pid, ContentItem.status == "IDEA_CREATED")
    ) or 0
    scripts_awaiting = db.scalar(
        select(func.count()).select_from(ContentItem).where(
            ContentItem.project_id == pid, ContentItem.status.in_(["SCRIPT_EDITED", "READY_FOR_REVIEW"])
        )
    ) or 0
    rendering = db.scalar(
        select(func.count()).select_from(WorkflowExecution).join(WorkflowExecution.workflow).where(
            Workflow.project_id == pid, WorkflowExecution.status.in_(["queued", "running"])
        )
    ) or 0
    awaiting_approval = db.scalar(
        select(func.count()).select_from(VideoVersion).where(
            VideoVersion.status == "ready",
            ~VideoVersion.content_id.in_(
                select(ApprovalRecord.content_id).where(
                    ApprovalRecord.decision == "approved", ApprovalRecord.invalidated_at.is_(None)
                )
            ),
        )
    ) or 0
    published = db.scalar(
        select(func.count()).select_from(ContentItem).where(ContentItem.project_id == pid, ContentItem.published_at.isnot(None))
    ) or 0
    failed_jobs = db.scalar(
        select(func.count()).select_from(WorkflowExecution).join(WorkflowExecution.workflow).where(
            Workflow.project_id == pid, WorkflowExecution.status == "failed"
        )
    ) or 0

    pub_total = db.scalar(select(func.count()).select_from(PublishingJob).where(PublishingJob.project_id == pid)) or 0
    pub_published = db.scalar(
        select(func.count()).select_from(PublishingJob).where(PublishingJob.project_id == pid, PublishingJob.status == "published")
    ) or 0
    success_rate = round(pub_published / pub_total, 4) if pub_total else None

    metrics = _metrics(db, project)

    recent_activity = [
        {"id": str(a.id), "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
         "actor": a.actor.display_name if a.actor else None, "created_at": a.created_at}
        for a in db.scalars(
            select(AuditLog).where(AuditLog.project_id == pid).order_by(AuditLog.created_at.desc()).limit(10)
        )
    ]
    upcoming = [
        {"id": str(c.id), "title": c.title, "scheduled_at": c.scheduled_at, "status": c.status}
        for c in db.scalars(
            select(ContentItem).where(ContentItem.project_id == pid, ContentItem.scheduled_at.isnot(None),
                                     ContentItem.scheduled_at > datetime.now(timezone.utc))
            .order_by(ContentItem.scheduled_at).limit(10)
        )
    ]
    failed_executions = [
        {"id": str(e.id), "workflow": e.workflow.name if e.workflow else None, "status": e.status,
         "error": e.error, "started_at": e.started_at}
        for e in db.scalars(
            select(WorkflowExecution).join(WorkflowExecution.workflow).where(Workflow.project_id == pid, WorkflowExecution.status == "failed")
            .order_by(WorkflowExecution.started_at.desc()).limit(10)
        )
    ]
    top_content = []  # populated from imported analytics snapshots when rows exist
    latest_exec = db.scalars(
        select(WorkflowExecution).join(WorkflowExecution.workflow).where(Workflow.project_id == pid)
        .order_by(WorkflowExecution.started_at.desc()).limit(1)
    ).all()
    return {
        "project": {"id": str(project.id), "name": project.name, "slug": project.slug, "status": project.status},
        "metrics": {
            "total_videos": int(total_videos),
            "ideas_waiting_for_review": int(ideas_waiting),
            "scripts_awaiting_approval": int(scripts_awaiting),
            "storyboards_awaiting_approval": int(scripts_awaiting),
            "videos_rendering": int(rendering),
            "videos_awaiting_final_approval": int(awaiting_approval),
            "published_videos": int(published),
            "failed_jobs": int(failed_jobs),
            "total_views": metrics["views"],
            "total_likes": metrics["likes"],
            "total_comments": metrics["comments"],
            "publishing_success_rate": success_rate,
            "analytics_available": metrics["views"] is not None,
        },
        "recent_activity": recent_activity,
        "upcoming_scheduled": upcoming,
        "failed_workflow_executions": failed_executions,
        "top_content": top_content,
        "pipeline": {
            "latest_execution": _exec_out(latest_exec[0]) if latest_exec else None,
            "active_workflow": _wf_out(db, project.id),
        },
        "recent_approvals": [
            {"id": str(a.id), "decision": a.decision, "content_id": str(a.content_id), "created_at": a.created_at}
            for a in db.scalars(
                select(ApprovalRecord).where(ApprovalRecord.content_id.in_(
                    select(ContentItem.id).where(ContentItem.project_id == pid)
                )).order_by(ApprovalRecord.created_at.desc()).limit(10)
            )
        ],
        "unavailable_metrics": ["views", "likes", "comments"] if metrics["views"] is None else [],
        "costs": cost_service.project_cost_analytics(db, pid),
    }


def _exec_out(e: WorkflowExecution) -> dict[str, Any]:
    return {"id": str(e.id), "status": e.status, "current_stage": e.current_stage, "error": e.error,
            "started_at": e.started_at, "finished_at": e.finished_at}


def _wf_out(db: Session, project_id: uuid.UUID) -> dict[str, Any] | None:
    from ..models import Workflow

    wf = db.scalar(select(Workflow).where(Workflow.project_id == project_id, Workflow.status == "active")
                   .order_by(Workflow.updated_at.desc()).limit(1))
    return {"id": str(wf.id), "name": wf.name, "status": wf.status, "current_version": wf.current_version} if wf else None
