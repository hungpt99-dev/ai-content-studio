from __future__ import annotations

import re
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user, project_access
from ..models import (
    AIProjectConfig,
    ContentItem,
    MediaAsset,
    Project,
    ProjectMember,
    ProjectSettings,
    ProviderConnection,
    PublishingJob,
    User,
    VideoVersion,
    Workflow,
    WorkflowExecution,
    utcnow,
)
from ..security import ROLE_RANK, hash_password

router = APIRouter(prefix="/api/projects", tags=["projects"])


class SlugIn(BaseModel):
    slug: str | None = None


class ProjectCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    slug: str | None = None
    description: str | None = None
    category: str | None = None
    language: str = "vi"
    target_audience: str | None = None
    timezone: str = "Asia/Ho_Chi_Minh"
    # Step 2/3/4/5/6
    platforms: list[str] = []
    topics: list[str] = []
    content_pillars: list[str] = []
    tone_of_voice: str | None = None
    content_formats: list[str] = []
    competitor_refs: list[str] = []
    content_restrictions: list[str] = []
    accent_color: str = "#0f766e"
    secondary_color: str = "#f59e0b"
    font_family: str = "Be Vietnam Pro, Inter, sans-serif"
    aspect_ratios: list[str] = ["9:16", "1:1", "16:9"]
    default_template_id: str | None = None
    default_render_engine: str = "hyperframes"
    default_resolution: str = "1080x1920"
    default_voice_id: str | None = None
    workflow_template_key: str = "top5-review"
    schedule_cron: str | None = None
    approval_rules: dict[str, Any] = {}
    membership_email: str | None = None


class ProjectUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    category: str | None = None
    language: str | None = None
    target_audience: str | None = None
    timezone: str | None = None
    accent_color: str | None = None
    secondary_color: str | None = None
    font_family: str | None = None
    aspect_ratios: list[str] | None = None
    publishing_frequency: str | None = None
    # strategy
    topics: list[str] | None = None
    content_pillars: list[str] | None = None
    tone_of_voice: str | None = None
    content_formats: list[str] | None = None
    competitor_refs: list[str] | None = None
    content_restrictions: list[str] | None = None
    # production
    default_template_id: str | None = None
    default_render_engine: str | None = None
    default_resolution: str | None = None
    default_voice_id: str | None = None
    # publishing
    default_visibility: str | None = None
    default_schedule: str | None = None
    approval_rules: dict[str, Any] | None = None


def _slugify(value: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")
    return base[:100] or "project"


def _get_project(db: Session, project_id: str) -> Project:
    project = db.get(Project, uuid.UUID(project_id))
    if project is None:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    return project


def _ensure_membership(db: Session, user: User, project: Project, role: str = "owner") -> None:
    existing = db.scalar(
        select(ProjectMember).where(ProjectMember.project_id == project.id, ProjectMember.user_id == user.id)
    )
    if existing is None:
        db.add(ProjectMember(project_id=project.id, user_id=user.id, project_role=role))


def _counts(db: Session, project_id: uuid.UUID) -> dict[str, Any]:
    content_q = select(ContentItem)
    total_content = db.scalar(select(func.count()).select_from(ContentItem).where(ContentItem.project_id == project_id)) or 0
    statuses = {
        row[0]: row[1]
        for row in db.execute(
            select(ContentItem.status, func.count()).where(ContentItem.project_id == project_id).group_by(ContentItem.status)
        ).all()
    }
    pending_approval = db.scalar(
        select(func.count()).select_from(VideoVersion).join(ContentItem, ContentItem.id == VideoVersion.content_id)
        .where(ContentItem.project_id == project_id, VideoVersion.status == "ready")
    ) or 0
    published = db.scalar(
        select(func.count()).select_from(ContentItem)
        .where(ContentItem.project_id == project_id, ContentItem.published_at.isnot(None))
    ) or 0
    failed = db.scalar(
        select(func.count()).select_from(WorkflowExecution)
        .join(Workflow, Workflow.id == WorkflowExecution.workflow_id)
        .where(Workflow.project_id == project_id, WorkflowExecution.status == "failed")
    ) or 0
    rendering = db.scalar(
        select(func.count()).select_from(WorkflowExecution)
        .join(Workflow, Workflow.id == WorkflowExecution.workflow_id)
        .where(Workflow.project_id == project_id, WorkflowExecution.status.in_(("queued", "running")))
    ) or 0
    return {
        "total_content": total_content,
        "statuses": statuses,
        "pending_approval": pending_approval,
        "published": published,
        "failed_executions": failed,
        "running_executions": rendering,
    }


@router.get("")
def list_projects(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Projects visible to the caller: all for owner/admin, otherwise memberships."""
    if user.global_role in ("owner", "admin"):
        rows = db.execute(select(Project, User).join(ProjectMember, ProjectMember.project_id == Project.id)
                          .where(ProjectMember.user_id == user.id)).all() if False else None
        projects = db.scalars(select(Project).where(Project.status == "active").order_by(Project.name)).all()
        items = []
        for p in projects:
            counts = _counts(db, p.id)
            items.append({
                "id": str(p.id), "name": p.name, "slug": p.slug, "status": p.status,
                "category": p.category, "language": p.language, "timezone": p.timezone,
                "accent_color": p.accent_color, "logo_url": p.logo_url,
                "role": "owner", "counts": counts,
            })
        return {"items": items, "role": "global_admin"}
    rows = db.execute(
        select(Project, ProjectMember.project_role)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == user.id, Project.status == "active")
        .order_by(Project.name)
    ).all()
    items = []
    for p, role in rows:
        counts = _counts(db, p.id)
        items.append({
            "id": str(p.id), "name": p.name, "slug": p.slug, "status": p.status,
            "category": p.category, "language": p.language, "timezone": p.timezone,
            "accent_color": p.accent_color, "logo_url": p.logo_url,
            "role": role, "counts": counts,
        })
    return {"items": items, "role": "member"}


@router.post("", status_code=201)
def create_project(body: ProjectCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_global_role", "message": "Only managers can create projects"})

    slug = _slugify(body.slug or body.name)
    existing = db.scalar(select(Project).where(Project.slug == slug))
    if existing:
        raise HTTPException(status_code=409, detail={"code": "slug_taken", "message": "A project with this slug already exists"})

    project = Project(
        org_id=user.org_id,
        name=body.name.strip(),
        slug=slug,
        description=body.description,
        category=body.category,
        language=body.language,
        target_audience=body.target_audience,
        timezone=body.timezone,
        created_by=user.id,
        accent_color=body.accent_color,
        secondary_color=body.secondary_color,
        aspect_ratios=body.aspect_ratios,
        publishing_frequency="3x/week",
    )
    db.add(project)
    db.flush()
    _ensure_membership(db, user, project, "owner")

    settings = ProjectSettings(
        project_id=project.id,
        topics=body.topics,
        content_pillars=body.content_pillars,
        tone_of_voice=body.tone_of_voice,
        content_formats=body.content_formats,
        competitor_refs=body.competitor_refs,
        content_restrictions=body.content_restrictions,
        default_template_id=uuid.UUID(body.default_template_id) if body.default_template_id else None,
        default_render_engine=body.default_render_engine,
        default_resolution=body.default_resolution,
        default_voice_id=body.default_voice_id,
        approval_rules=body.approval_rules,
    )
    db.add(settings)

    # Project-specific workflow from the chosen template (never shared).
    from .workflows import ensure_workflow_for_project

    try:
        ensure_workflow_for_project(db, project, body.workflow_template_key, schedule_cron=body.schedule_cron, actor=user, request=request)
    except Exception as exc:
        db.rollback()
        raise HTTPException(status_code=400, detail={"code": "workflow_template_unavailable", "message": str(exc)}) from exc

    if body.membership_email:
        member = db.scalar(select(User).where(User.email == body.membership_email.lower()))
        if member is None:
            raise HTTPException(status_code=404, detail={"code": "member_not_found"})
        if member.org_id != project.org_id:
            raise HTTPException(status_code=400, detail={"code": "member_wrong_org"})
        _ensure_membership(db, member, project, "editor")

    audit(db, user, "project.create", "project", str(project.id), str(project.id),
          {"name": project.name, "slug": project.slug, "workflow_template": body.workflow_template_key}, request)
    db.commit()
    db.refresh(project)
    return {"id": str(project.id), "name": project.name, "slug": project.slug}


@router.get("/{project_id}")
def get_project(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..deps import require_project_role

    try:
        project, membership = require_project_role(db, user, project_id, "viewer")
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})

    settings = db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project.id))
    members = db.execute(
        select(ProjectMember, User).join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == project.id).order_by(ProjectMember.created_at)
    ).all()
    workflows = db.scalars(select(Workflow).where(Workflow.project_id == project.id).order_by(Workflow.created_at.desc())).all()
    return {
        "project": {
            "id": str(project.id), "name": project.name, "slug": project.slug,
            "description": project.description, "category": project.category, "language": project.language,
            "target_audience": project.target_audience, "timezone": project.timezone, "status": project.status,
            "accent_color": project.accent_color, "secondary_color": project.secondary_color,
            "font_family": project.font_family, "aspect_ratios": project.aspect_ratios,
            "publishing_frequency": project.publishing_frequency,
            "created_at": project.created_at, "archived_at": project.archived_at,
        },
        "role": membership,
        "settings": _settings_out(settings) if settings else None,
        "members": [
            {
                "user_id": str(u.id), "email": u.email, "display_name": u.display_name,
                "global_role": u.global_role, "project_role": m.project_role,
            }
            for m, u in members
        ],
        "workflows": [
            {"id": str(w.id), "name": w.name, "key": w.key, "status": w.status,
             "current_version": w.current_version, "trigger_type": w.trigger_type}
            for w in workflows
        ],
        "counts": _counts(db, project.id),
    }


def _settings_out(s: ProjectSettings) -> dict[str, Any]:
    return {
        "topics": s.topics, "content_pillars": s.content_pillars, "tone_of_voice": s.tone_of_voice,
        "content_formats": s.content_formats, "competitor_refs": s.competitor_refs,
        "content_restrictions": s.content_restrictions, "typography": s.typography,
        "intro_outro": s.intro_outro, "subtitle_style": s.subtitle_style,
        "visual_style_guidelines": s.visual_style_guidelines,
        "default_template_id": str(s.default_template_id) if s.default_template_id else None,
        "default_render_engine": s.default_render_engine, "default_resolution": s.default_resolution,
        "default_voice_id": s.default_voice_id, "default_visibility": s.default_visibility,
        "default_schedule": s.default_schedule, "approval_rules": s.approval_rules,
    }


@router.patch("/{project_id}")
def update_project(project_id: str, body: ProjectUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project, _ = _require(db, user, project_id, "manager")
    changes: dict[str, Any] = {}
    for field, value in body.model_dump(exclude_unset=True).items():
        if value is None:
            continue
        setattr(project, field, value)
        changes[field] = value
    settings = db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == project.id))
    if settings and body.topics is not None:
        settings.topics = body.topics
    if settings and body.content_pillars is not None:
        settings.content_pillars = body.content_pillars
    if settings and body.tone_of_voice is not None:
        settings.tone_of_voice = body.tone_of_voice
    if settings and body.content_formats is not None:
        settings.content_formats = body.content_formats
    if settings and body.competitor_refs is not None:
        settings.competitor_refs = body.competitor_refs
    if settings and body.content_restrictions is not None:
        settings.content_restrictions = body.content_restrictions
    if settings and body.default_template_id is not None:
        settings.default_template_id = uuid.UUID(body.default_template_id) if body.default_template_id else None
    if settings and body.default_render_engine is not None:
        settings.default_render_engine = body.default_render_engine
    if settings and body.default_resolution is not None:
        settings.default_resolution = body.default_resolution
    if settings and body.default_voice_id is not None:
        settings.default_voice_id = body.default_voice_id or None
    if settings and body.default_visibility is not None:
        settings.default_visibility = body.default_visibility
    if settings and body.default_schedule is not None:
        settings.default_schedule = body.default_schedule or None
    if settings and body.approval_rules is not None:
        settings.approval_rules = body.approval_rules
    project.updated_at = utcnow()
    audit(db, user, "project.update", "project", project.id, project.id, changes, request)
    db.commit()
    return {"ok": True, "updated": list(changes.keys())}


def _require(db: Session, user: User, project_id: str, min_role: str):
    from ..deps import require_project_role

    try:
        return require_project_role(db, user, project_id, min_role)
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})


@router.post("/{project_id}/duplicate", status_code=201)
def duplicate_project(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    source, _ = _require(db, user, project_id, "manager")
    slug = _slugify(f"{source.slug}-copy-{uuid.uuid4().hex[:4]}")
    copy = Project(
        org_id=source.org_id, name=f"{source.name} (copy)", slug=slug, description=source.description,
        category=source.category, language=source.language, target_audience=source.target_audience,
        timezone=source.timezone, created_by=user.id, accent_color=source.accent_color,
        secondary_color=source.secondary_color, font_family=source.font_family,
        aspect_ratios=list(source.aspect_ratios or []), publishing_frequency=source.publishing_frequency,
    )
    db.add(copy)
    db.flush()
    _ensure_membership(db, user, copy, "owner")

    src_settings = db.scalar(select(ProjectSettings).where(ProjectSettings.project_id == source.id))
    if src_settings:
        db.add(ProjectSettings(
            project_id=copy.id, topics=list(src_settings.topics or []), content_pillars=list(src_settings.content_pillars or []),
            tone_of_voice=src_settings.tone_of_voice, content_formats=list(src_settings.content_formats or []),
            competitor_refs=list(src_settings.competitor_refs or []), content_restrictions=list(src_settings.content_restrictions or []),
            typography=dict(src_settings.typography or {}), intro_outro=dict(src_settings.intro_outro or {}),
            subtitle_style=dict(src_settings.subtitle_style or {}), visual_style_guidelines=src_settings.visual_style_guidelines,
            default_template_id=src_settings.default_template_id, default_render_engine=src_settings.default_render_engine,
            default_resolution=src_settings.default_resolution, default_voice_id=src_settings.default_voice_id,
            default_visibility=src_settings.default_visibility, default_schedule=src_settings.default_schedule,
            approval_rules=dict(src_settings.approval_rules or {}),
        ))

    # Prompts are copied as new versions; social accounts and credentials are NOT copied.
    from ..models import Prompt, PromptVersion

    src_prompts = db.scalars(select(Prompt).where(Prompt.project_id == source.id)).all()
    for prompt in src_prompts:
        new_prompt = Prompt(
            org_id=copy.org_id, project_id=copy.id, category=prompt.category, name=prompt.name,
            description=prompt.description, system_prompt=prompt.system_prompt, user_template=prompt.user_template,
            output_format=prompt.output_format, model_connection_id=prompt.model_connection_id, model=prompt.model,
            temperature=prompt.temperature, top_p=prompt.top_p, max_tokens=prompt.max_tokens,
            status="active", current_version=1, created_by=user.id,
        )
        db.add(new_prompt)
        db.flush()
        db.add(PromptVersion(
            prompt_id=new_prompt.id, version=1, system_prompt=prompt.system_prompt, user_template=prompt.user_template,
            variables=prompt.variables if hasattr(prompt, "variables") else [], model=prompt.model,
            temperature=prompt.temperature, output_format=prompt.output_format, changelog="Copied from source project",
            created_by=user.id,
        ))

    # Workflow is re-created from the same template with independent settings.
    src_wf = db.scalar(select(Workflow).where(Workflow.project_id == source.id, Workflow.status == "active"))
    if src_wf:
        from .workflows import clone_workflow

        clone_workflow(db, copy, src_wf, actor=user, request=request)

    audit(db, user, "project.duplicate", "project", copy.id, copy.id, {"source": str(source.id)}, request)
    db.commit()
    return {"id": str(copy.id), "name": copy.name, "slug": copy.slug}


@router.post("/{project_id}/archive")
def archive_project(project_id: str, body: dict[str, Any] | None = None, request: Request = None,
                    user: User = Depends(current_user), db: Session = Depends(get_db)):
    project, _ = _require(db, user, project_id, "manager")
    project.status = "archived"
    project.archived_at = utcnow()
    project.archive_reason = (body or {}).get("reason")
    audit(db, user, "project.archive", "project", project.id, project.id, {"reason": project.archive_reason}, request)
    db.commit()
    return {"ok": True, "status": project.status}


@router.post("/{project_id}/delete")
def delete_project(project_id: str, body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project, _ = _require(db, user, project_id, "owner")
    confirm = body.get("confirm") or ""
    if confirm != project.name:
        raise HTTPException(status_code=400, detail={"code": "confirmation_mismatch", "message": "Type the project name to confirm deletion"})

    content_count = db.scalar(select(func.count()).select_from(ContentItem).where(ContentItem.project_id == project.id)) or 0
    asset_count = db.scalar(select(func.count()).select_from(MediaAsset).where(MediaAsset.project_id == project.id)) or 0
    if content_count or asset_count:
        raise HTTPException(status_code=409, detail={
            "code": "dependencies_present",
            "message": "Project still contains content or media assets. Archive or migrate them first.",
            "content_count": content_count,
            "asset_count": asset_count,
        })
    db.delete(project)
    audit(db, user, "project.delete", "project", project.id, project.id, {"name": project.name}, request)
    db.commit()
    return {"ok": True}


@router.get("/{project_id}/overview")
def overview(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project, _ = _require(db, user, project_id, "viewer")
    from .analytics import project_overview

    return project_overview(db, project, user)


@router.get("/{project_id}/members")
def list_members(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require(db, user, project_id, "viewer")
    rows = db.execute(
        select(ProjectMember, User).join(User, User.id == ProjectMember.user_id)
        .where(ProjectMember.project_id == uuid.UUID(project_id)).order_by(ProjectMember.created_at)
    ).all()
    return {
        "items": [
            {"user_id": str(u.id), "email": u.email, "display_name": u.display_name,
             "global_role": u.global_role, "project_role": m.project_role}
            for m, u in rows
        ]
    }


class MemberIn(BaseModel):
    email: str
    project_role: str = "editor"


@router.post("/{project_id}/members", status_code=201)
def add_member(project_id: str, body: MemberIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require(db, user, project_id, "manager")
    if body.project_role not in ROLE_RANK:
        raise HTTPException(status_code=400, detail={"code": "invalid_role"})
    target = db.scalar(select(User).where(User.email == body.email.lower()))
    if target is None or target.org_id != _get_project(db, project_id).org_id:
        raise HTTPException(status_code=404, detail={"code": "user_not_found_in_org"})
    existing = db.scalar(select(ProjectMember).where(ProjectMember.project_id == uuid.UUID(project_id), ProjectMember.user_id == target.id))
    if existing:
        existing.project_role = body.project_role
    else:
        db.add(ProjectMember(project_id=uuid.UUID(project_id), user_id=target.id, project_role=body.project_role))
    audit(db, user, "project.member_update", "project_member", str(target.id), project_id, {"role": body.project_role}, request)
    db.commit()
    return {"ok": True}


@router.patch("/{project_id}/members/{user_id}")
def update_member(project_id: str, user_id: str, body: MemberIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require(db, user, project_id, "manager")
    member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == uuid.UUID(project_id), ProjectMember.user_id == uuid.UUID(user_id)))
    if member is None:
        raise HTTPException(status_code=404, detail={"code": "member_not_found"})
    member.project_role = body.project_role
    audit(db, user, "project.member_update", "project_member", user_id, project_id, {"role": body.project_role}, request)
    db.commit()
    return {"ok": True}


@router.delete("/{project_id}/members/{user_id}")
def remove_member(project_id: str, user_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require(db, user, project_id, "manager")
    member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == uuid.UUID(project_id), ProjectMember.user_id == uuid.UUID(user_id)))
    if member is None:
        raise HTTPException(status_code=404, detail={"code": "member_not_found"})
    if member.project_role == "owner" and user.global_role not in ("owner", "admin"):
        raise HTTPException(status_code=400, detail={"code": "cannot_remove_owner"})
    db.delete(member)
    audit(db, user, "project.member_remove", "project_member", user_id, project_id, {}, request)
    db.commit()
    return {"ok": True}


@router.get("/{project_id}/ai-config")
def ai_config(project_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require(db, user, project_id, "viewer")
    configs = db.scalars(select(AIProjectConfig).where(AIProjectConfig.project_id == uuid.UUID(project_id)).order_by(AIProjectConfig.task)).all()
    return {
        "items": [
            {
                "id": str(c.id), "task": c.task, "model": c.model, "parameters": c.parameters,
                "is_default": c.is_default, "fallback_model": c.fallback_model,
                "connection": (
                    {
                        "id": str(c.provider_connection_id),
                        "provider": _provider_name(db, c.provider_connection_id),
                        "base_url": (
                            db.get(ProviderConnection, c.provider_connection_id).base_url
                            if c.provider_connection_id else None
                        ),
                        "has_secret": bool(
                            db.get(ProviderConnection, c.provider_connection_id).api_key_ciphertext
                            if c.provider_connection_id else False
                        ),
                    }
                    if c.provider_connection_id else None
                ),
            }
            for c in configs
        ],
        "tasks": ["research", "script", "storyboard", "image", "voice", "qc", "metadata"],
    }


def _provider_name(db: Session, provider_id) -> str | None:
    if not provider_id:
        return None
    from ..models import ProviderConnection

    row = db.get(ProviderConnection, provider_id)
    return row.provider if row else None


class AIConfigIn(BaseModel):
    provider_connection_id: str | None = None
    model: str | None = None
    parameters: dict[str, Any] = {}
    is_default: bool = False
    fallback_model: str | None = None


@router.put("/{project_id}/ai-config/{task}")
def update_ai_config(project_id: str, task: str, body: AIConfigIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require(db, user, project_id, "manager")
    if task not in {"research", "script", "storyboard", "image", "voice", "qc", "metadata"}:
        raise HTTPException(status_code=400, detail={"code": "invalid_task"})
    cfg = db.scalar(
        select(AIProjectConfig).where(AIProjectConfig.project_id == uuid.UUID(project_id), AIProjectConfig.task == task)
    )
    if cfg is None:
        cfg = AIProjectConfig(project_id=uuid.UUID(project_id), task=task)
        db.add(cfg)
    cfg.provider_connection_id = uuid.UUID(body.provider_connection_id) if body.provider_connection_id else None
    cfg.model = body.model
    cfg.parameters = body.parameters
    cfg.fallback_model = body.fallback_model
    if body.is_default:
        for other in db.scalars(select(AIProjectConfig).where(AIProjectConfig.project_id == uuid.UUID(project_id), AIProjectConfig.id != cfg.id)).all():
            other.is_default = False
    cfg.is_default = body.is_default
    audit(db, user, "ai_config.update", "ai_project_config", str(cfg.id), project_id, {"task": task, "model": body.model}, request)
    db.commit()
    return {"ok": True, "id": str(cfg.id)}
