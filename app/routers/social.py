"""Social accounts and publishing. Publishing is hard-blocked without a valid approval
for the exact current video version. Platform adapters are explicit and optional."""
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
    Project,
    ProjectSocialAccount,
    PublishingJob,
    PublishingLog,
    SocialAccount,
    User,
    VideoVersion,
)
from ..security import encrypt_secret

router = APIRouter(prefix="/api", tags=["publishing"])

PLATFORMS = ["tiktok", "youtube", "facebook", "instagram", "other"]
# No live platform SDK is configured in this environment. Adding a platform here is
# the only supported way to make publishing live; until then jobs stop at "blocked".
from ..services.publishing import ADAPTERS as PLATFORM_ADAPTERS

ADAPTERS: dict[str, str] = dict(PLATFORM_ADAPTERS)


class AccountIn(BaseModel):
    platform: str
    account_label: str = Field(min_length=2, max_length=160)
    platform_account_id: str | None = None
    handle: str | None = None
    avatar_url: str | None = None
    capabilities: dict[str, Any] = {}
    credentials: dict[str, str] = {}


class AssignIn(BaseModel):
    account_id: str
    is_default: bool = False
    publish_scope: str = "scheduled"


class PublishIn(BaseModel):
    content_id: str
    social_account_id: str
    scheduled_at: str | None = None


def _current_video(db: Session, content: ContentItem) -> VideoVersion | None:
    return db.scalar(
        select(VideoVersion).where(VideoVersion.content_id == content.id).order_by(VideoVersion.version.desc()).limit(1)
    )


def _valid_approval(db: Session, content: ContentItem, video: VideoVersion) -> ApprovalRecord | None:
    return db.scalar(
        select(ApprovalRecord).where(
            ApprovalRecord.content_id == content.id,
            ApprovalRecord.video_version_id == video.id,
            ApprovalRecord.decision == "approved",
            ApprovalRecord.invalidated_at.is_(None),
        ).limit(1)
    )


@router.get("/social/accounts")
def list_accounts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = db.scalars(select(SocialAccount).where(SocialAccount.org_id == user.org_id).order_by(SocialAccount.created_at)).all()
    return {"items": [_account_out(a) for a in rows]}


def _account_out(a: SocialAccount) -> dict[str, Any]:
    return {
        "id": str(a.id), "platform": a.platform, "account_label": a.account_label,
        "platform_account_id": a.platform_account_id, "handle": a.handle, "is_active": a.is_active,
        "status": a.status, "capabilities": a.capabilities or {}, "last_error": a.last_error,
        "connected_at": a.connected_at, "disconnected_at": a.disconnected_at,
        "has_credentials": bool(a.access_token_ciphertext),
    }


@router.post("/social/accounts", status_code=201)
def connect_account(body: AccountIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if body.platform not in PLATFORMS:
        raise HTTPException(status_code=400, detail={"code": "invalid_platform", "allowed": PLATFORMS})
    account = SocialAccount(
        org_id=user.org_id, platform=body.platform, account_label=body.account_label,
        platform_account_id=body.platform_account_id, handle=body.handle, avatar_url=body.avatar_url,
        capabilities=body.capabilities, status="connected" if body.capabilities else "unverified",
        connected_at=datetime.now(timezone.utc),
    )
    if body.credentials.get("access_token"):
        account.access_token_ciphertext = encrypt_secret(body.credentials["access_token"])
    if body.credentials.get("refresh_token"):
        account.refresh_token_ciphertext = encrypt_secret(body.credentials["refresh_token"])
    db.add(account)
    audit(db, user, "social.connect", "social_account", account.id, None,
          {"platform": account.platform, "label": account.account_label}, request)
    db.commit()
    return {"id": str(account.id)}


@router.post("/social/accounts/{account_id}/disconnect")
def disconnect(account_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    account = db.get(SocialAccount, uuid.UUID(account_id))
    if account is None or account.org_id != user.org_id:
        raise HTTPException(status_code=404, detail={"code": "account_not_found"})
    account.status = "revoked"
    account.disconnected_at = datetime.now(timezone.utc)
    account.access_token_ciphertext = None
    account.refresh_token_ciphertext = None
    audit(db, user, "social.disconnect", "social_account", account.id, None, {}, request)
    db.commit()
    return {"ok": True}


@router.get("/projects/{project_id}/social-accounts")
def list_project_accounts(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "viewer")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    rows = db.execute(
        select(ProjectSocialAccount, SocialAccount)
        .join(SocialAccount, SocialAccount.id == ProjectSocialAccount.account_id)
        .where(ProjectSocialAccount.project_id == uuid.UUID(project_id))
    ).all()
    return {"items": [
        {"id": str(p.id), "account": _account_out(a), "is_default": p.is_default, "publish_scope": p.publish_scope}
        for p, a in rows
    ]}


@router.post("/projects/{project_id}/social-accounts", status_code=201)
def assign_account(project_id: str, body: AssignIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    account = db.get(SocialAccount, uuid.UUID(body.account_id))
    if account is None or account.org_id != project.org_id:
        raise HTTPException(status_code=404, detail={"code": "account_not_found"})
    existing = db.scalar(
        select(ProjectSocialAccount).where(ProjectSocialAccount.project_id == project.id,
                                          ProjectSocialAccount.account_id == account.id)
    )
    if existing:
        existing.is_default = body.is_default
        existing.publish_scope = body.publish_scope
    else:
        if body.is_default:
            for other in db.scalars(select(ProjectSocialAccount).where(ProjectSocialAccount.project_id == project.id)).all():
                other.is_default = False
        db.add(ProjectSocialAccount(project_id=project.id, account_id=account.id, is_default=body.is_default,
                                   publish_scope=body.publish_scope))
    audit(db, user, "social.assign", "social_account", account.id, str(project.id), {}, request)
    db.commit()
    return {"ok": True}


@router.delete("/projects/{project_id}/social-accounts/{account_id}")
def unassign(project_id: str, account_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    row = db.scalar(select(ProjectSocialAccount).where(ProjectSocialAccount.project_id == project.id,
                                                      ProjectSocialAccount.account_id == uuid.UUID(account_id)))
    if row:
        db.delete(row)
    audit(db, user, "social.unassign", "social_account", account_id, str(project.id), {}, request)
    db.commit()
    return {"ok": True}


@router.get("/publishing")
def list_publishing(project_id: str | None = None, content_id: str | None = None,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(PublishingJob).order_by(PublishingJob.created_at.desc())
    if project_id:
        stmt = stmt.where(PublishingJob.project_id == uuid.UUID(project_id))
    if content_id:
        stmt = stmt.where(PublishingJob.content_id == uuid.UUID(content_id))
    if user.global_role not in ("owner", "admin"):
        from ..models import ProjectMember

        allowed = db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all()
        stmt = stmt.where(PublishingJob.project_id.in_(allowed))
    rows = db.execute(stmt.limit(100)).scalars().all()
    return {"items": [
        {"id": str(j.id), "project_id": str(j.project_id), "content_id": str(j.content_id),
         "video_version_id": str(j.video_version_id), "platform": j.platform, "status": j.status,
         "attempt": j.attempt, "scheduled_at": j.scheduled_at, "published_at": j.published_at,
         "external_url": j.external_url, "error": j.error, "created_at": j.created_at}
        for j in rows
    ]}


@router.post("/publishing", status_code=201)
def publish(body: PublishIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    content = db.get(ContentItem, uuid.UUID(body.content_id))
    if content is None:
        raise HTTPException(status_code=404, detail={"code": "content_not_found"})
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, str(content.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    account = db.get(SocialAccount, uuid.UUID(body.social_account_id))
    if account is None or account.org_id != project.org_id:
        raise HTTPException(status_code=404, detail={"code": "account_not_found"})
    assigned = db.scalar(
        select(ProjectSocialAccount).where(ProjectSocialAccount.project_id == project.id,
                                          ProjectSocialAccount.account_id == account.id)
    )
    if account is None or assigned is None:
        raise HTTPException(status_code=400, detail={"code": "account_not_assigned_to_project"})

    video = _current_video(db, content)
    if video is None:
        raise HTTPException(status_code=409, detail={"code": "no_video_to_publish", "message": "Render this content before publishing."})
    approval = _valid_approval(db, content, video)
    if approval is None:
        raise HTTPException(status_code=409, detail={
            "code": "approval_required",
            "message": "Publishing is blocked: the current video version has no valid approval.",
            "video_version": video.version,
        })

    adapter = ADAPTERS.get(account.platform)
    job = PublishingJob(
        project_id=project.id, content_id=content.id, video_version_id=video.id, approval_record_id=approval.id,
        social_account_id=account.id, platform=account.platform,
        status="queued" if adapter else "blocked",
        scheduled_at=datetime_from_iso(body.scheduled_at),
        error=None if adapter else "No publishing adapter configured for this platform.",
    )
    db.add(job)
    db.flush()
    db.add(PublishingLog(publishing_job_id=job.id, level="info",
                        message="Queued" if adapter else "Blocked: no platform adapter",
                        metadata={"platform": account.platform, "video_version": video.version}))
    audit(db, user, "publishing.request", "publishing_job", job.id, str(project.id),
          {"platform": account.platform, "video_version": video.version, "approval_id": str(approval.id),
           "adapter": bool(adapter)}, request)
    db.commit()
    return {"id": str(job.id), "status": job.status}


@router.post("/publishing/{job_id}/retry")
def retry_publish(job_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(PublishingJob, uuid.UUID(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "publishing_job_not_found"})
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, str(job.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    content = db.get(ContentItem, job.content_id)
    video = _current_video(db, content)
    approval = _valid_approval(db, content, video) if video else None
    if approval is None:
        raise HTTPException(status_code=409, detail={"code": "approval_required"})
    adapter = ADAPTERS.get(job.platform)
    job.attempt = (job.attempt or 1) + 1
    job.status = "queued" if adapter else "blocked"
    job.error = None if adapter else "No publishing adapter configured for this platform."
    db.add(PublishingLog(publishing_job_id=job.id, level="info",
                        message="Retry queued" if adapter else "Retry blocked: no platform adapter"))
    audit(db, user, "publishing.retry", "publishing_job", job.id, str(project.id), {"attempt": job.attempt}, request)
    db.commit()
    return {"ok": True, "status": job.status}


@router.get("/publishing/{job_id}/logs")
def publish_logs(job_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    job = db.get(PublishingJob, uuid.UUID(job_id))
    if job is None:
        raise HTTPException(status_code=404, detail={"code": "publishing_job_not_found"})
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, str(job.project_id), "viewer")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    rows = db.scalars(select(PublishingLog).where(PublishingLog.publishing_job_id == job.id)
                     .order_by(PublishingLog.created_at)).all()
    return {"items": [{"level": l.level, "message": l.message, "metadata": l.metadata, "created_at": l.created_at} for l in rows]}


def datetime_from_iso(value: str | None):
    if not value:
        return None
    from datetime import datetime

    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
