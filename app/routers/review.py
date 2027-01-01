"""Video review, timestamp comments and version-bound approvals."""
from __future__ import annotations

import hashlib
import hmac
import time
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select, update, and_
from sqlalchemy.orm import Session

from ..config import SECRET_KEY
from ..db import get_db
from ..services import cost as cost_service
from ..deps import audit, current_user
from ..models import (
    ApprovalRecord,
    ContentItem,
    ContentVersion,
    MediaAsset,
    Project,
    QCReport,
    ReviewComment,
    User,
    VideoVersion,
    utcnow,
)

router = APIRouter(prefix="/api", tags=["review"])

DECISIONS = {"approved", "rejected", "changes_requested", "send_back_script", "send_back_storyboard"}


class CommentIn(BaseModel):
    timestamp_seconds: float | None = None
    category: str = "general"
    severity: str = "normal"
    body: str = Field(min_length=1, max_length=4000)
    target_asset_id: str | None = None
    target_field: str | None = None


class DecisionIn(BaseModel):
    decision: str
    notes: str | None = None
    confirm_version: str | None = None


def _video(db: Session, video_id: str, user: User, min_role: str = "reviewer") -> tuple[VideoVersion, ContentItem, Project]:
    video = db.get(VideoVersion, uuid.UUID(video_id))
    if video is None:
        raise HTTPException(status_code=404, detail={"code": "video_not_found"})
    content = db.get(ContentItem, video.content_id)
    project = db.get(Project, content.project_id)
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(project.id), min_role)
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return video, content, project


def _signed_token(video_id: str, minutes: int = 30) -> str:
    exp = int(time.time()) + minutes * 60
    sig = hmac.new(SECRET_KEY.encode(), f"{video_id}:{exp}".encode(), hashlib.sha256).hexdigest()
    return f"{exp}.{sig}"


def _valid_token(video_id: str, token: str | None) -> bool:
    if not token or "." not in token:
        return False
    exp, sig = token.split(".", 1)
    expected = hmac.new(SECRET_KEY.encode(), f"{video_id}:{exp}".encode(), hashlib.sha256).hexdigest()
    return hmac.compare_digest(sig, expected) and int(exp) >= time.time()


def _video_out(db: Session, video: VideoVersion, content: ContentItem, project: Project, token: str | None) -> dict[str, Any]:
    qc = db.scalar(select(QCReport).where(QCReport.video_version_id == video.id).order_by(QCReport.created_at.desc()).limit(1))
    active_approval = db.scalar(
        select(ApprovalRecord).where(ApprovalRecord.video_version_id == video.id, ApprovalRecord.invalidated_at.is_(None))
        .order_by(ApprovalRecord.created_at.desc()).limit(1)
    )
    comment_count = db.scalar(
        select(func.count()).select_from(ReviewComment).where(ReviewComment.video_version_id == video.id)
    ) or 0
    return {
        "id": str(video.id), "content_id": str(content.id), "content_title": content.title,
        "project_id": str(project.id), "project_name": project.name, "version": video.version,
        "status": video.status, "render_hash": video.render_hash, "template_version": video.template_version,
        "storage_path": video.storage_path, "width": video.width, "height": video.height,
        "duration_seconds": video.duration_seconds, "filesize_bytes": video.filesize_bytes,
        "created_at": video.created_at, "mime_type": video.mime_type,
        "playback_url": f"/api/videos/{video.id}/stream",
        "download_url": f"/api/videos/{video.id}/download?token={token}" if token else None,
        "qc": {"status": qc.status if qc else None, "summary": qc.summary if qc else None, "checks": qc.checks if qc else {}},
        "active_approval": {
            "id": str(active_approval.id), "decision": active_approval.decision,
            "decided_by": str(active_approval.decided_by) if active_approval.decided_by else None,
            "notes": active_approval.notes, "created_at": active_approval.created_at,
        } if active_approval else None,
        "comment_count": comment_count,
    }


@router.get("/review/queue")
def review_queue(
    project_id: str | None = None,
    status: str | None = None,
    page: int = 1, page_size: int = 20,
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    from ..deps import require_project_role

    stmt = select(VideoVersion, ContentItem, Project).join(ContentItem, ContentItem.id == VideoVersion.content_id)\
        .join(Project, Project.id == ContentItem.project_id)
    latest = (
        select(VideoVersion.content_id, func.max(VideoVersion.version).label("version"))
        .group_by(VideoVersion.content_id)
        .subquery("latest_video_version")
    )
    stmt = stmt.join(
        latest,
        and_(VideoVersion.content_id == latest.c.content_id, VideoVersion.version == latest.c.version),
    )
    if project_id:
        try:
            project, _ = require_project_role(db, user, project_id, "reviewer")
        except LookupError:
            raise HTTPException(status_code=404, detail={"code": "project_not_found"})
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
        stmt = stmt.where(Project.id == project.id)
    elif user.global_role not in ("owner", "admin"):
        from ..models import ProjectMember

        member_ids = db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all()
        stmt = stmt.where(Project.id.in_(member_ids))
    if status:
        stmt = stmt.where(VideoVersion.status == status)
    else:
        stmt = stmt.where(VideoVersion.status == "ready")
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = db.execute(stmt.order_by(VideoVersion.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    token = _signed_token("queue")  # placeholder replaced per item below
    items = []
    for video, content, project in rows:
        single = _signed_token(video.id)
        items.append(_video_out(db, video, content, project, single))
    return {"items": items, "page": page, "page_size": page_size, "total": total}


@router.get("/videos/{video_id}")
def get_video(video_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    video, content, project = _video(db, video_id, user, "reviewer")
    versions = db.scalars(
        select(VideoVersion).where(VideoVersion.content_id == content.id).order_by(VideoVersion.version.desc())
    ).all()
    approvals = db.scalars(
        select(ApprovalRecord).where(ApprovalRecord.content_id == content.id).order_by(ApprovalRecord.created_at.desc())
    ).all()
    comments = db.scalars(
        select(ReviewComment).where(ReviewComment.video_version_id == video.id).order_by(ReviewComment.created_at)
    ).all()
    current = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id, ContentVersion.version == content.current_version)
    )
    return {
        "video": _video_out(db, video, content, project, _signed_token(video.id)),
        "content": {"id": str(content.id), "title": content.title, "topic": content.topic, "angle": content.angle,
                    "status": content.status, "current_version": content.current_version},
        "project": {"id": str(project.id), "name": project.name, "slug": project.slug},
        "current_content_version": {"id": str(current.id), "version": current.version} if current else None,
        "versions": [{"id": str(v.id), "version": v.version, "status": v.status, "render_hash": v.render_hash,
                      "created_at": v.created_at, "storage_path": v.storage_path} for v in versions],
        "approvals": [{"id": str(a.id), "decision": a.decision, "video_version_id": str(a.video_version_id),
                       "decided_by": str(a.decided_by) if a.decided_by else None, "notes": a.notes,
                       "created_at": a.created_at, "invalidated_at": a.invalidated_at,
                       "invalidation_reason": a.invalidation_reason} for a in approvals],
        "comments": [{"id": str(c.id), "timestamp_seconds": c.timestamp_seconds, "category": c.category,
                      "severity": c.severity, "body": c.body, "target_asset_id": str(c.target_asset_id) if c.target_asset_id else None,
                      "target_field": c.target_field, "resolved": c.resolved, "author_id": str(c.author_id) if c.author_id else None,
                      "created_at": c.created_at} for c in comments],
        "assets": [{"id": str(a.id), "file_name": a.file_name, "kind": a.kind, "license": a.license,
                    "verification_status": a.verification_status}
                   for a in db.scalars(select(MediaAsset).where(MediaAsset.project_id == project.id).limit(50))],
        "costs": cost_service.video_costs(db, video.id),
        "content_costs": cost_service.content_costs(db, content.id),
        "content_versions": [
            {"id": str(cv.id), "version": cv.version, "status": cv.status, "created_at": cv.created_at}
            for cv in db.scalars(
                select(ContentVersion).where(ContentVersion.content_id == content.id).order_by(ContentVersion.version.desc())
            ).all()
        ],
    }


@router.get("/videos/{video_id}/versions")
def video_versions(video_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    video, content, project = _video(db, video_id, user, "reviewer")
    rows = db.scalars(
        select(VideoVersion).where(VideoVersion.content_id == content.id).order_by(VideoVersion.version.asc())
    ).all()
    out = []
    for idx, v in enumerate(rows):
        diff = {}
        if idx > 0:
            prev = rows[idx - 1]
            diff = {
                "render_hash_changed": prev.render_hash != v.render_hash,
                "storage_changed": prev.storage_path != v.storage_path,
                "version_gap": v.version - prev.version,
            }
        out.append({"id": str(v.id), "version": v.version, "status": v.status, "render_hash": v.render_hash,
                    "created_at": v.created_at, "storage_path": v.storage_path, "is_current": v.id == video.id, **diff})
    return {"items": out, "current_version": video.version}


@router.post("/videos/{video_id}/comments")
def add_comment(video_id: str, body: CommentIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    video, content, project = _video(db, video_id, user, "reviewer")
    comment = ReviewComment(
        content_id=content.id, video_version_id=video.id, author_id=user.id,
        timestamp_seconds=body.timestamp_seconds, category=body.category, severity=body.severity,
        body=body.body, target_asset_id=uuid.UUID(body.target_asset_id) if body.target_asset_id else None,
        target_field=body.target_field,
    )
    db.add(comment)
    audit(db, user, "review.comment", "review_comment", comment.id, str(project.id),
          {"video_version_id": str(video.id), "category": body.category, "timestamp": body.timestamp_seconds}, request)
    db.commit()
    return {"ok": True, "id": str(comment.id)}


@router.post("/videos/{video_id}/decision")
def decide(video_id: str, body: DecisionIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    video, content, project = _video(db, video_id, user, "reviewer")
    if body.decision not in DECISIONS:
        raise HTTPException(status_code=400, detail={"code": "invalid_decision"})
    if body.confirm_version is not None and str(body.confirm_version) != str(video.version):
        raise HTTPException(status_code=409, detail={"code": "version_conflict", "message": "The video changed since it was reviewed."})
    if content.created_by == user.id:
        raise HTTPException(status_code=403, detail={"code": "self_approval_not_allowed", "message": "The author cannot approve their own video."})
    # One active decision per video version: supersede any older active row first.
    db.execute(
        update(ApprovalRecord)
        .where(ApprovalRecord.video_version_id == video.id, ApprovalRecord.invalidated_at.is_(None))
        .values(invalidated_at=utcnow(), invalidation_reason="superseded by new decision")
    )
    record = ApprovalRecord(
        content_id=content.id, video_version_id=video.id, requested_by=user.id, decided_by=user.id,
        decision=body.decision, notes=body.notes,
    )
    db.add(record)
    if body.decision == "approved":
        content.status = "APPROVED"
    else:
        content.status = "REVISION_REQUIRED"
    audit(db, user, f"review.decision_{body.decision}", "approval_record", record.id, str(project.id),
          {"video_version_id": str(video.id), "video_version": video.version, "notes": body.notes}, request)
    db.commit()
    return {"ok": True, "approval_id": str(record.id), "content_status": content.status}


@router.get("/videos/{video_id}/stream")
def stream_video(video_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    video, content, project = _video(db, video_id, user, "reviewer")
    return FileResponse(
        video.storage_path, media_type=video.mime_type or "video/mp4", filename=f"{content.title[:80]}-{video.version}.mp4",
    )


@router.get("/videos/{video_id}/download")
def download_video(video_id: str, token: str | None = None, db: Session = Depends(get_db), user: User = Depends(current_user)):
    video, content, project = _video(db, video_id, user, "reviewer")
    if not _valid_token(video.id, token):
        raise HTTPException(status_code=403, detail={"code": "invalid_or_expired_token"})
    return FileResponse(video.storage_path, media_type="video/mp4", filename=f"{content.title[:80]}-{video.version}.mp4")
