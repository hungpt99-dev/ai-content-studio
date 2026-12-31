"""AI Content Studio — database models.

All application data lives in PostgreSQL schema `studio` (database n8n_content).
Every project-owned row carries project_id; cross-project access is enforced in
the service layer, never only in the UI.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timezone

from sqlalchemy import (
    Boolean, Column, Date, DateTime, ForeignKey, ForeignKeyConstraint, Integer, JSON, Text, BigInteger,
    Index, UniqueConstraint, String, Float, Numeric,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, relationship


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class Org(Base):
    __tablename__ = "organizations"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    name = Column(Text, nullable=False)
    slug = Column(String(64), nullable=False, unique=True)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class User(Base):
    __tablename__ = "users"
    __table_args__ = (Index("ix_users_email", "email", unique=True),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    email = Column(String(320), nullable=False)
    password_hash = Column(Text, nullable=False)
    display_name = Column(String(160), nullable=False)
    global_role = Column(String(32), nullable=False, default="viewer")  # owner|admin|manager|editor|reviewer|viewer
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    last_login_at = Column(DateTime(timezone=True))


class ProjectMember(Base):
    __tablename__ = "project_members"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_project_member"),
        Index("ix_project_members_user", "user_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    project_role = Column(String(32), nullable=False, default="viewer")  # owner|manager|editor|reviewer|viewer
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class Project(Base):
    __tablename__ = "projects"
    __table_args__ = (Index("ix_projects_org", "org_id"), Index("ix_projects_slug", "slug", unique=True))

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name = Column(Text, nullable=False)
    slug = Column(String(120), nullable=False)
    description = Column(Text)
    category = Column(String(80))
    language = Column(String(16), default="vi")
    target_audience = Column(Text)
    timezone = Column(String(64), default="Asia/Ho_Chi_Minh")
    status = Column(String(32), nullable=False, default="active")  # active|archived
    logo_url = Column(Text)
    accent_color = Column(String(32), default="#0f766e")
    secondary_color = Column(String(32), default="#f59e0b")
    currency = Column(String(8), default="USD")
    font_family = Column(String(160), default="Be Vietnam Pro, Inter, sans-serif")
    aspect_ratios = Column(JSON, default=lambda: ["9:16", "1:1", "16:9"])
    publishing_frequency = Column(String(80), default="3x/week")
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)
    archived_at = Column(DateTime(timezone=True))
    archive_reason = Column(Text)

    members = relationship("ProjectMember", back_populates="project", cascade="all, delete-orphan")
    settings = relationship("ProjectSettings", uselist=False, cascade="all, delete-orphan")


class ProjectSettings(Base):
    """Project-specific strategy, visual identity, production and publishing config.

    Kept in narrow, typed columns so the common fields stay queryable while the
    long-tail strategy blocks remain JSON. Nothing here is shared between projects.
    """

    __tablename__ = "project_settings"
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True)
    # content strategy
    topics = Column(JSON, default=list)
    content_pillars = Column(JSON, default=list)
    tone_of_voice = Column(Text)
    content_formats = Column(JSON, default=list)
    competitor_refs = Column(JSON, default=list)
    content_restrictions = Column(JSON, default=list)
    # visual identity
    typography = Column(JSON, default=dict)
    intro_outro = Column(JSON, default=dict)
    subtitle_style = Column(JSON, default=dict)
    visual_style_guidelines = Column(Text)
    # production
    default_template_id = Column(UUID(as_uuid=True), ForeignKey("templates.id"))
    default_render_engine = Column(String(80), default="hyperframes")
    default_resolution = Column(String(32), default="1080x1920")
    default_voice_id = Column(String(120))
    # publishing defaults
    default_visibility = Column(String(32), default="public")
    default_schedule = Column(String(120))
    approval_rules = Column(JSON, default=dict)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Template(Base):
    __tablename__ = "templates"
    __table_args__ = (Index("ix_templates_org", "org_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))  # NULL = shared/global
    name = Column(Text, nullable=False)
    kind = Column(String(48), nullable=False)  # video|intro|outro|ranking|tier_list|countdown|versus|showcase|subtitle|background
    description = Column(Text)
    version = Column(String(32), nullable=False, default="1.0.0")
    supported_formats = Column(JSON, default=list)
    input_schema = Column(JSON, default=dict)
    status = Column(String(32), nullable=False, default="active")  # active|draft|retired
    preview_url = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class SocialAccount(Base):
    __tablename__ = "social_accounts"
    __table_args__ = (Index("ix_social_org", "org_id"), Index("ix_social_platform", "platform"))

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    platform = Column(String(48), nullable=False)  # tiktok|youtube|facebook|instagram|other
    account_label = Column(String(160), nullable=False)
    platform_account_id = Column(String(160))
    handle = Column(String(160))
    avatar_url = Column(Text)
    is_active = Column(Boolean, default=True, nullable=False)
    capabilities = Column(JSON, default=dict)  # verified platform permissions
    status = Column(String(32), nullable=False, default="connected")  # connected|expired|revoked|unverified
    access_token_ciphertext = Column(Text)
    refresh_token_ciphertext = Column(Text)
    last_error = Column(Text)
    oauth_scopes = Column(JSON, default=dict)
    oauth_expires_at = Column(DateTime(timezone=True))
    connected_at = Column(DateTime(timezone=True))
    disconnected_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProjectSocialAccount(Base):
    __tablename__ = "project_social_accounts"
    __table_args__ = (UniqueConstraint("project_id", "account_id", name="uq_project_social"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    account_id = Column(UUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="CASCADE"), nullable=False)
    is_default = Column(Boolean, default=False, nullable=False)
    publish_scope = Column(String(32), default="scheduled")  # manual|scheduled|auto
    config = Column(JSON, default=dict)


class ProviderConnection(Base):
    """Global, encrypted provider connection. Secrets are never returned by API."""

    __tablename__ = "provider_connections"
    __table_args__ = (Index("ix_providers_org", "org_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name = Column(Text, nullable=False)
    provider = Column(String(48), nullable=False)  # openai|anthropic|openai_compatible|local
    base_url = Column(Text)
    api_key_ciphertext = Column(Text)  # AES-GCM envelope, see security.py
    default_model = Column(String(160))
    is_default = Column(Boolean, default=False, nullable=False)
    status = Column(String(32), nullable=False, default="unknown")  # unknown|ok|error|unverified
    last_tested_at = Column(DateTime(timezone=True))
    last_error = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AIProjectConfig(Base):
    """Project-specific model selection for a task. References a global connection."""

    __tablename__ = "ai_project_configs"
    __table_args__ = (
        UniqueConstraint("project_id", "task", name="uq_project_ai_task"),
        Index("ix_ai_project_project", "project_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    task = Column(String(64), nullable=False)  # research|script|storyboard|image|voice|qc|metadata
    provider_connection_id = Column(UUID(as_uuid=True), ForeignKey("provider_connections.id", ondelete="SET NULL"))
    model = Column(String(160))
    parameters = Column(JSON, default=dict)  # temperature, top_p, max_tokens, ...
    is_default = Column(Boolean, default=False, nullable=False)
    fallback_model = Column(String(160))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ContentItem(Base):
    __tablename__ = "content_items"
    __table_args__ = (
        Index("ix_content_project_status", "project_id", "status"),
        Index("ix_content_project_created", "project_id", "created_at"),
        Index("ix_content_search", "project_id", "title"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    title = Column(Text, nullable=False)
    description = Column(Text)
    topic = Column(String(240))
    angle = Column(Text)
    format = Column(String(48), default="short_video")  # short_video|long_video|reel|shorts|tier_list
    target_platform = Column(String(48), default="tiktok")
    status = Column(String(48), nullable=False, default="IDEA_CREATED")
    current_version = Column(Integer, default=1, nullable=False)
    is_test = Column(Boolean, default=False, nullable=False)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    scheduled_at = Column(DateTime(timezone=True))
    published_url = Column(Text)
    published_at = Column(DateTime(timezone=True))
    archived_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class ContentVersion(Base):
    """Immutable-ish snapshot of a content item's production state."""

    __tablename__ = "content_versions"
    __table_args__ = (
        UniqueConstraint("content_id", "version", name="uq_content_version"),
        Index("ix_content_versions_content", "content_id", "version"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    status = Column(String(48), nullable=False, default="DRAFT")
    script = Column(JSON, default=dict)
    storyboard = Column(JSON, default=dict)
    research = Column(JSON, default=dict)
    assets = Column(JSON, default=list)
    template_id = Column(UUID(as_uuid=True), ForeignKey("templates.id"))
    ai_config_id = Column(UUID(as_uuid=True), ForeignKey("ai_project_configs.id"))
    prompt_ids = Column(JSON, default=list)
    render_hash = Column(Text)
    video_asset_id = Column(UUID(as_uuid=True), ForeignKey("media_assets.id"))
    render_status = Column(String(32), default="not_rendered")  # not_rendered|rendering|rendered|failed
    qc_status = Column(String(32), default="not_run")  # not_run|passed|failed
    qc_report = Column(JSON, default=dict)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    changed_fields = Column(JSON, default=list)


class Script(Base):
    """Editable script for a content version. Scenes are the regeneration units."""

    __tablename__ = "scripts"
    __table_args__ = (UniqueConstraint("content_version_id", "version", name="uq_script_version"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_version_id = Column(UUID(as_uuid=True), ForeignKey("content_versions.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    hook = Column(Text)
    scenes = Column(JSON, default=list)  # [{id, start, dur, narration, subtitle, visual}]
    verdict = Column(Text)
    cta = Column(Text)
    meta = Column(JSON, default=dict)
    updated_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class Storyboard(Base):
    __tablename__ = "storyboards"
    __table_args__ = (UniqueConstraint("content_version_id", "version", name="uq_storyboard_version"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_version_id = Column(UUID(as_uuid=True), ForeignKey("content_versions.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    scenes = Column(JSON, default=list)
    notes = Column(Text)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class MediaAsset(Base):
    __tablename__ = "media_assets"
    __table_args__ = (
        Index("ix_media_project", "project_id"),
        Index("ix_media_sha", "sha256"),
        Index("ix_media_org", "org_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))  # NULL = global/shared
    kind = Column(String(48), nullable=False)  # product_image|video|background|music|sfx|logo|font|other
    file_name = Column(Text, nullable=False)
    mime_type = Column(String(120))
    size_bytes = Column(BigInteger)
    width = Column(Integer)
    height = Column(Integer)
    duration_seconds = Column(Float)
    storage_path = Column(Text, nullable=False)
    source_url = Column(Text)
    creator = Column(String(160))
    license = Column(String(120))
    license_url = Column(Text)
    verification_status = Column(String(32), default="unverified")  # unverified|verified|rejected
    sha256 = Column(String(64))
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    usage_count = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    archived_at = Column(DateTime(timezone=True))


class AssetLicense(Base):
    __tablename__ = "asset_licenses"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    asset_id = Column(UUID(as_uuid=True), ForeignKey("media_assets.id", ondelete="CASCADE"), nullable=False)
    license_type = Column(String(120), nullable=False)
    license_url = Column(Text)
    commercial_use = Column(Boolean, default=False, nullable=False)
    attribution_required = Column(Boolean, default=False, nullable=False)
    verified_by = Column(String(160))
    verified_at = Column(DateTime(timezone=True))
    notes = Column(Text)


class Prompt(Base):
    __tablename__ = "prompts"
    __table_args__ = (
        Index("ix_prompts_project", "project_id"),
        Index("ix_prompts_org", "org_id"),
        Index("ix_prompts_category", "category"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))  # NULL = org-global prompt
    category = Column(String(64), nullable=False)
    name = Column(Text, nullable=False)
    description = Column(Text)
    system_prompt = Column(Text, nullable=False)
    user_template = Column(Text, nullable=False)
    output_format = Column(String(48), default="text")
    model_connection_id = Column(UUID(as_uuid=True), ForeignKey("provider_connections.id", ondelete="SET NULL"))
    model = Column(String(160))
    temperature = Column(Float, default=0.2)
    top_p = Column(Float, default=1.0)
    max_tokens = Column(Integer, default=2000)
    status = Column(String(32), nullable=False, default="active")  # active|archived
    current_version = Column(Integer, default=1, nullable=False)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class PromptVersion(Base):
    __tablename__ = "prompt_versions"
    __table_args__ = (
        UniqueConstraint("prompt_id", "version", name="uq_prompt_version"),
        Index("ix_prompt_versions_prompt", "prompt_id", "version"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    prompt_id = Column(UUID(as_uuid=True), ForeignKey("prompts.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    system_prompt = Column(Text, nullable=False)
    user_template = Column(Text, nullable=False)
    variables = Column(JSON, default=list)
    model = Column(String(160))
    temperature = Column(Float, default=0.2)
    output_format = Column(String(48), default="text")
    changelog = Column(Text)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class WorkflowTemplate(Base):
    __tablename__ = "workflow_templates"
    __table_args__ = (Index("ix_wf_templates_key", "key", unique=True),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    key = Column(String(80), nullable=False, unique=True)
    name = Column(Text, nullable=False)
    description = Column(Text)
    stages = Column(JSON, default=list)  # canonical stage definitions
    is_preset = Column(Boolean, default=True, nullable=False)


class Workflow(Base):
    __tablename__ = "workflows"
    __table_args__ = (
        UniqueConstraint("project_id", "key", name="uq_workflow_project_key"),
        Index("ix_workflows_project", "project_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    template_id = Column(UUID(as_uuid=True), ForeignKey("workflow_templates.id"))
    key = Column(String(80), nullable=False)
    name = Column(Text, nullable=False)
    status = Column(String(32), nullable=False, default="draft")  # draft|active|archived
    current_version = Column(Integer, default=1, nullable=False)
    trigger_type = Column(String(48), default="manual")  # manual|schedule|webhook
    schedule_cron = Column(String(120))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class WorkflowVersion(Base):
    __tablename__ = "workflow_versions"
    __table_args__ = (
        UniqueConstraint("workflow_id", "version", name="uq_workflow_version"),
        Index("ix_workflow_versions_workflow", "workflow_id", "version"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id = Column(UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    stages = Column(JSON, default=list)
    settings = Column(JSON, default=dict)
    changelog = Column(Text)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class WorkflowExecution(Base):
    __tablename__ = "workflow_executions"
    __table_args__ = (
        Index("ix_wf_exec_workflow", "workflow_id", "started_at"),
        Index("ix_wf_exec_status", "status"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    workflow_id = Column(UUID(as_uuid=True), ForeignKey("workflows.id", ondelete="CASCADE"), nullable=False)
    workflow_version = Column(Integer, default=1, nullable=False)
    status = Column(String(32), nullable=False, default="queued")  # queued|running|succeeded|failed|cancelled|paused
    current_stage = Column(String(80))
    trigger_type = Column(String(48), default="manual")
    triggered_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="SET NULL"))
    n8n_execution_id = Column(String(120))
    error = Column(Text)
    started_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True))
    duration_ms = Column(Integer)


class WorkflowStageExecution(Base):
    __tablename__ = "workflow_stage_executions"
    __table_args__ = (
        Index("ix_wf_stage_exec", "execution_id", "order_index"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="CASCADE"), nullable=False)
    order_index = Column(Integer, nullable=False)
    stage_key = Column(String(80), nullable=False)
    stage_name = Column(String(160))
    status = Column(String(32), nullable=False, default="pending")  # pending|running|succeeded|failed|skipped
    attempt = Column(Integer, default=1, nullable=False)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    duration_ms = Column(Integer)
    error = Column(Text)
    input_data = Column(JSON, default=dict)
    output_data = Column(JSON, default=dict)


class ProductionJob(Base):
    __tablename__ = "production_jobs"
    __table_args__ = (
        Index("ix_prod_job_status", "status"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False)
    workflow_execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL"))
    video_version_id = Column(UUID(as_uuid=True), ForeignKey("content_versions.id"))
    status = Column(String(32), nullable=False, default="queued")  # queued|running|succeeded|failed|cancelled
    attempt = Column(Integer, default=1, nullable=False)
    queued_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    error = Column(Text)
    renderer_job_id = Column(String(160))


class RenderJob(Base):
    __tablename__ = "render_jobs"
    __table_args__ = (
        Index("ix_render_job_content", "content_id", "created_at"),
        Index("ix_render_job_status", "status", "next_attempt_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    production_job_id = Column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="SET NULL"))
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False)
    content_version_id = Column(UUID(as_uuid=True), ForeignKey("content_versions.id"))
    test_run_id = Column(UUID(as_uuid=True), ForeignKey("test_runs.id", ondelete="SET NULL"))
    template = Column(String(160))
    scope = Column(String(32), default="full")  # full|video|hook|scene|verdict|cta|narration
    operations = Column(JSON, default=dict)
    output_path = Column(Text)
    render_hash = Column(Text)
    duration_seconds = Column(Float)
    width = Column(Integer)
    height = Column(Integer)
    fps = Column(Integer)
    status = Column(String(32), nullable=False, default="queued")  # queued|running|succeeded|failed|cancelled
    qc_status = Column(String(32), default="not_run")
    qc_report = Column(JSON, default=dict)
    error = Column(Text)
    attempt = Column(Integer, default=1, nullable=False)
    max_attempts = Column(Integer, default=3, nullable=False)
    next_attempt_at = Column(DateTime(timezone=True))
    heartbeat_at = Column(DateTime(timezone=True))
    progress = Column(Integer, default=0, nullable=False)
    worker_id = Column(String(128))
    queued_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    cost_usd = Column(Float, default=0.0, nullable=False)
    cost_credits = Column(Float, default=0.0, nullable=False)
    started_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    finished_at = Column(DateTime(timezone=True))


class VideoVersion(Base):
    """A render that reviewers can inspect. Approvals bind to this row's id/hash."""

    __tablename__ = "video_versions"
    __table_args__ = (
        UniqueConstraint("content_version_id", "version", name="uq_video_version"),
        Index("ix_video_versions_content", "content_id", "version"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False)
    content_version_id = Column(UUID(as_uuid=True), ForeignKey("content_versions.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    render_job_id = Column(UUID(as_uuid=True), ForeignKey("render_jobs.id"))
    storage_path = Column(Text, nullable=False)
    mime_type = Column(String(80), default="video/mp4")
    width = Column(Integer)
    height = Column(Integer)
    duration_seconds = Column(Float)
    filesize_bytes = Column(BigInteger)
    render_hash = Column(Text)
    template_version = Column(String(64))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    status = Column(String(32), nullable=False, default="ready")  # ready|processing|failed|superseded


class QCReport(Base):
    __tablename__ = "qc_reports"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    video_version_id = Column(UUID(as_uuid=True), ForeignKey("video_versions.id", ondelete="CASCADE"), nullable=False)
    status = Column(String(32), nullable=False, default="passed")  # passed|failed|skipped
    checks = Column(JSON, default=dict)
    summary = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ApprovalRecord(Base):
    """Decision bound to one exact video_version. Superseding renders invalidate it."""

    __tablename__ = "approval_records"
    __table_args__ = (
        Index("ix_approval_video", "video_version_id"),
        Index("ix_approval_content", "content_id", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_id = Column(UUID(as_uuid=True), nullable=False)
    video_version_id = Column(UUID(as_uuid=True), nullable=False)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    decided_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    decision = Column(String(32), nullable=False)  # approved|rejected|changes_requested|send_back_script|send_back_storyboard
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    invalidated_at = Column(DateTime(timezone=True))
    invalidation_reason = Column(Text)


class ReviewComment(Base):
    __tablename__ = "review_comments"
    __table_args__ = (
        Index("ix_comments_video", "video_version_id", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    content_id = Column(UUID(as_uuid=True), nullable=False)
    video_version_id = Column(UUID(as_uuid=True), ForeignKey("video_versions.id", ondelete="CASCADE"), nullable=False)
    author_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    timestamp_seconds = Column(Float)
    category = Column(String(48), default="general")  # general|visual|audio|subtitle|script|asset|narration
    severity = Column(String(24), default="normal")  # low|normal|high|blocking
    body = Column(Text, nullable=False)
    target_asset_id = Column(UUID(as_uuid=True))
    target_field = Column(String(80))
    resolved = Column(Boolean, default=False, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class PublishingJob(Base):
    __tablename__ = "publishing_jobs"
    __table_args__ = (
        Index("ix_pub_job_content", "content_id", "created_at"),
        Index("ix_pub_job_status", "status"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False)
    video_version_id = Column(UUID(as_uuid=True), nullable=False)
    approval_record_id = Column(UUID(as_uuid=True), ForeignKey("approval_records.id"))
    social_account_id = Column(UUID(as_uuid=True), ForeignKey("social_accounts.id"))
    platform = Column(String(48), nullable=False)
    status = Column(String(32), nullable=False, default="blocked")  # blocked|queued|publishing|published|failed|skipped
    attempt = Column(Integer, default=1, nullable=False)
    scheduled_at = Column(DateTime(timezone=True))
    published_at = Column(DateTime(timezone=True))
    external_post_id = Column(Text)
    external_url = Column(Text)
    error = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class PublishingLog(Base):
    __tablename__ = "publishing_logs"
    __table_args__ = ()

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    publishing_job_id = Column(UUID(as_uuid=True), ForeignKey("publishing_jobs.id", ondelete="CASCADE"), nullable=False)
    level = Column(String(24), default="info")
    message = Column(Text, nullable=False)
    event_metadata = Column(JSON, default=dict)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class AnalyticsSnapshot(Base):
    __tablename__ = "analytics_snapshots"
    __table_args__ = (
        Index("ix_analytics_project_date", "project_id", "metric_date"),
        Index("ix_analytics_content_date", "content_id", "metric_date"),
        Index("ix_analytics_source", "source"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"))
    social_account_id = Column(UUID(as_uuid=True), ForeignKey("social_accounts.id", ondelete="SET NULL"))
    platform = Column(String(48))
    metric_date = Column(Date, nullable=False)
    views = Column(BigInteger, default=0)
    likes = Column(BigInteger, default=0)
    comments = Column(BigInteger, default=0)
    shares = Column(BigInteger, default=0)
    watch_time_seconds = Column(BigInteger)
    source = Column(String(48), nullable=False, default="manual")  # imported|calculated|manual
    imported_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebhookEndpoint(Base):
    __tablename__ = "webhook_endpoints"
    __table_args__ = (Index("ix_webhook_org", "org_id"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(160), nullable=False)
    url = Column(Text, nullable=False)
    secret = Column(Text, nullable=False)  # AES-GCM envelope from security.encrypt_secret
    events = Column(JSON, default=list)
    is_active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class WebhookDelivery(Base):
    __tablename__ = "webhook_deliveries"
    __table_args__ = (Index("ix_webhook_delivery_status", "status", "created_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    endpoint_id = Column(UUID(as_uuid=True), ForeignKey("webhook_endpoints.id", ondelete="CASCADE"), nullable=False)
    event = Column(String(64), nullable=False)
    payload = Column(JSON, default=dict)
    status = Column(String(24), nullable=False, default="pending")  # pending|delivered|failed
    attempts = Column(Integer, default=0, nullable=False)
    last_error = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    delivered_at = Column(DateTime(timezone=True))


class AuditLog(Base):
    __tablename__ = "audit_logs"
    __table_args__ = (
        Index("ix_audit_project", "project_id", "created_at"),
        Index("ix_audit_actor", "actor_id", "created_at"),
        Index("ix_audit_action", "action", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    actor_id = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    action = Column(String(120), nullable=False)
    entity_type = Column(String(64))
    entity_id = Column(String(120))
    project_id = Column(UUID(as_uuid=True))
    details = Column(JSON, default=dict)
    ip = Column(String(64))
    user_agent = Column(String(256), default=None)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# ---------------------------------------------------------------------------
# Cost registry, cost ledger, budgets and test studio
# ---------------------------------------------------------------------------

class ProviderPricing(Base):
    """Versioned provider pricing registry.

    Prices are never hardcoded in the frontend. Each row is effective for a
    date range; lookups pick the latest row effective at the usage timestamp.
    """

    __tablename__ = "provider_pricing"
    __table_args__ = (
        Index("ix_pricing_lookup", "org_id", "provider", "service", "pricing_type", "effective_from"),
        Index("ix_pricing_org", "org_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    provider = Column(String(64), nullable=False)          # openai | elevenlabs | serper | renderer | ...
    service = Column(String(120), nullable=False)           # model name or service, e.g. gpt-4o-mini
    pricing_type = Column(String(32), nullable=False)       # input|output|tts|search|render|storage|other
    unit = Column(String(32), nullable=False)               # token|char|call|image|second|gb_month|asset
    unit_price = Column(Numeric(18, 10), nullable=False, default=0)
    currency = Column(String(8), nullable=False, default="USD")
    effective_from = Column(Date, nullable=False, default=lambda: utcnow().date())
    effective_to = Column(Date, nullable=True)
    source_url = Column(Text)
    verified_at = Column(DateTime(timezone=True))
    notes = Column(Text)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class FxRate(Base):
    """Recorded exchange rate used for converted reporting.

    Historical cost events keep the rate captured when they were recorded, so a
    later rate change never rewrites history.
    """

    __tablename__ = "fx_rates"
    __table_args__ = (UniqueConstraint("base", "quote", "effective_date", name="uq_fx_rate"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    base = Column(String(8), nullable=False)
    quote = Column(String(8), nullable=False)
    rate = Column(Numeric(18, 10), nullable=False)  # 1 base = rate quote
    effective_date = Column(Date, nullable=False)
    source = Column(String(160))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class CostEvent(Base):
    """Append-only cost ledger. Estimates are never represented as actual charges."""

    __tablename__ = "cost_events"
    __table_args__ = (
        Index("ix_cost_project_time", "project_id", "occurred_at"),
        Index("ix_cost_content_time", "content_id", "occurred_at"),
        Index("ix_cost_video", "video_version_id"),
        Index("ix_cost_job", "production_job_id"),
        Index("ix_cost_test_run", "test_run_id"),
        Index("ix_cost_idem", "idempotency_key", unique=True),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="SET NULL"))
    production_job_id = Column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="SET NULL"))
    video_version_id = Column(UUID(as_uuid=True), ForeignKey("video_versions.id", ondelete="SET NULL"))
    workflow_execution_id = Column(UUID(as_uuid=True), ForeignKey("workflow_executions.id", ondelete="SET NULL"))
    workflow_run_id = Column(String(120))
    test_run_id = Column(UUID(as_uuid=True), ForeignKey("test_runs.id", ondelete="SET NULL"))
    render_job_id = Column(UUID(as_uuid=True), ForeignKey("render_jobs.id", ondelete="SET NULL"))

    stage = Column(String(48), nullable=False)        # research|idea_generation|script_generation|fact_verification|storyboard|media_discovery|media_acquisition|tts|rendering|storage|other
    category = Column(String(120))
    provider = Column(String(64), nullable=False)
    model_service = Column(String(160))
    input_tokens = Column(Integer, default=0)
    output_tokens = Column(Integer, default=0)
    characters = Column(Integer, default=0)
    usage_quantity = Column(Numeric(18, 6), default=0)
    unit = Column(String(32), default="token")
    unit_price = Column(Numeric(18, 10), default=0)
    currency = Column(String(8), nullable=False, default="USD")
    amount_original = Column(Numeric(18, 8), default=0)
    fx_rate = Column(Numeric(18, 10), default=1)      # currency -> USD at event time
    amount_usd = Column(Numeric(18, 8), default=0)
    is_estimated = Column(Boolean, default=False, nullable=False)
    is_actual = Column(Boolean, default=False, nullable=False)
    status = Column(String(24), nullable=False, default="estimated")  # actual|estimated|pending|failed|refunded
    source = Column(String(48), nullable=False, default="calculated")  # provider_reported|pricing_calculated|calculated|unknown
    idempotency_key = Column(String(160), nullable=False)
    occurred_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    event_metadata = Column(JSON, default=dict)


class CostSummary(Base):
    """Materialized rollup for a content/video/job/test-run scope."""

    __tablename__ = "cost_summaries"
    __table_args__ = (
        UniqueConstraint("scope", "scope_id", name="uq_cost_summary_scope"),
        Index("ix_cost_summary_project", "project_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"))
    video_version_id = Column(UUID(as_uuid=True), ForeignKey("video_versions.id", ondelete="CASCADE"))
    production_job_id = Column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="CASCADE"))
    test_run_id = Column(UUID(as_uuid=True), ForeignKey("test_runs.id", ondelete="CASCADE"))
    scope = Column(String(32), nullable=False)  # content|video|job|test_run
    scope_id = Column(String(64), nullable=False)
    currency = Column(String(8), nullable=False, default="USD")
    estimated_total = Column(Numeric(18, 8), default=0)
    actual_total = Column(Numeric(18, 8), default=0)
    pending_total = Column(Numeric(18, 8), default=0)
    failed_total = Column(Numeric(18, 8), default=0)
    refunded_total = Column(Numeric(18, 8), default=0)
    event_count = Column(Integer, default=0)
    breakdown = Column(JSON, default=dict)
    computed_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ProjectBudget(Base):
    """Organization/project/content/job/provider budget with configurable thresholds."""

    __tablename__ = "project_budgets"
    __table_args__ = (
        Index("ix_budget_project", "project_id"),
        Index("ix_budget_scope", "scope", "scope_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    scope = Column(String(32), nullable=False, default="project")  # organization|project|content|production_job|provider
    scope_id = Column(String(64))                # content/job id or provider name; null for org/project
    name = Column(String(160), nullable=False)
    currency = Column(String(8), nullable=False, default="USD")
    amount = Column(Numeric(18, 8), nullable=False)
    warning_thresholds = Column(JSON, default=lambda: [0.7, 0.9, 1.0])
    policy = Column(String(24), nullable=False, default="block")  # warn|block
    active = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class BudgetAlert(Base):
    __tablename__ = "budget_alerts"
    __table_args__ = (Index("ix_budget_alert_project", "project_id", "created_at"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"))
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    budget_id = Column(UUID(as_uuid=True), ForeignKey("project_budgets.id", ondelete="SET NULL"))
    level = Column(String(24), nullable=False)  # warning|critical|blocked
    utilization = Column(Numeric(18, 6), default=0)
    message = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    resolved_at = Column(DateTime(timezone=True))


class TestRun(Base):
    """A content/video test execution with its own temporary configuration."""

    __tablename__ = "test_runs"
    __table_args__ = (
        Index("ix_test_runs_project", "project_id", "created_at"),
        Index("ix_test_runs_status", "status"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    name = Column(String(160), nullable=False)
    mode = Column(String(24), nullable=False, default="content")     # content|video
    execution_mode = Column(String(24), nullable=False, default="dry_run")  # dry_run|full_render
    status = Column(String(32), nullable=False, default="draft")      # draft|validating|estimated|ready|running|succeeded|failed|cancelled
    topic = Column(String(240))
    format = Column(String(48), nullable=False, default="top5_countdown")
    target_platform = Column(String(48), default="tiktok")
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="SET NULL"))
    video_version_id = Column(UUID(as_uuid=True), ForeignKey("video_versions.id", ondelete="SET NULL"))
    production_job_id = Column(UUID(as_uuid=True), ForeignKey("production_jobs.id", ondelete="SET NULL"))
    render_job_id = Column(UUID(as_uuid=True), ForeignKey("render_jobs.id", ondelete="SET NULL"))

    configuration = Column(JSON, default=dict)   # user-supplied test configuration
    ai_overrides = Column(JSON, default=dict)
    media_config = Column(JSON, default=dict)
    voice_config = Column(JSON, default=dict)
    video_config = Column(JSON, default=dict)
    budget_config = Column(JSON, default=dict)
    effective_configuration = Column(JSON, default=dict)
    estimated_cost = Column(JSON, default=dict)
    budget_check = Column(JSON, default=dict)
    error = Column(Text)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class TestRunStep(Base):
    __tablename__ = "test_run_steps"
    __table_args__ = (Index("ix_test_steps_run", "test_run_id", "step_index"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    test_run_id = Column(UUID(as_uuid=True), ForeignKey("test_runs.id", ondelete="CASCADE"), nullable=False)
    step_index = Column(Integer, nullable=False)
    name = Column(String(120), nullable=False)
    status = Column(String(24), nullable=False, default="pending")  # pending|running|succeeded|skipped|failed
    output = Column(JSON, default=dict)
    cost_event_ids = Column(JSON, default=list)
    duration_ms = Column(Integer)
    error = Column(Text)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))


class ProjectConfigVersion(Base):
    """Versioned production configuration snapshots (test promotions included)."""

    __tablename__ = "project_config_versions"
    __table_args__ = (Index("ix_cfg_versions_project", "project_id", "version"),)

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    version = Column(Integer, nullable=False)
    source = Column(String(32), nullable=False, default="manual")  # manual|test_promotion
    changelog = Column(Text)
    settings = Column(JSON, default=dict)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class StyleTemplate(Base):
    """A reusable visual/style template derived from a rea-video analysis.

    Additive to the content-oriented ``Template`` model. This is a style spec
    (shots, captions, audio, prompts, constraints, unknowns), not a content
    template with an input_schema/preview render.
    """

    __tablename__ = "style_templates"
    __table_args__ = (
        Index("ix_style_templates_org", "org_id"),
        Index("ix_style_templates_project", "project_id"),
        Index("ix_style_templates_status", "status"),
        Index("ix_style_templates_created", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))  # NULL = org-level
    name = Column(String(160), nullable=False)
    description = Column(Text)
    kind = Column(String(48), nullable=False, default="video")
    status = Column(String(32), nullable=False, default="draft")  # draft|active|retired
    current_version = Column(String(32), nullable=False, default="1.0.0")
    source_sha256 = Column(String(64))
    source_filename = Column(String(255))
    source_url = Column(Text)
    source_duration_seconds = Column(Float)
    source_width = Column(Integer)
    source_height = Column(Integer)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class StyleTemplateVersion(Base):
    """Immutable normalized style spec for one template version."""

    __tablename__ = "style_template_versions"
    __table_args__ = (
        UniqueConstraint("template_id", "version", name="uq_style_template_versions"),
        Index("ix_style_template_versions_template", "template_id", "created_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    template_id = Column(UUID(as_uuid=True), ForeignKey("style_templates.id", ondelete="CASCADE"), nullable=False)
    version = Column(String(32), nullable=False)
    spec = Column(JSON, nullable=False, default=dict)
    status = Column(String(32), nullable=False, default="active")  # active|draft|retired
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("style_analyses.id", ondelete="SET NULL"))
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class StyleAnalysis(Base):
    """One rea-video analysis run (analysis-only; never plan/remake)."""

    __tablename__ = "style_analyses"
    __table_args__ = (
        Index("ix_style_analyses_org", "org_id"),
        Index("ix_style_analyses_status", "status"),
        Index("ix_style_analyses_created", "created_at"),
        Index("ix_style_analyses_template", "template_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"))
    template_id = Column(UUID(as_uuid=True), ForeignKey("style_templates.id", ondelete="SET NULL"))
    template_version_id = Column(UUID(as_uuid=True), ForeignKey("style_template_versions.id", ondelete="SET NULL"))
    source_kind = Column(String(16), nullable=False, default="upload")  # upload|url
    source_filename = Column(String(255))
    source_url = Column(Text)
    storage_path = Column(Text)
    sha256 = Column(String(64))
    size_bytes = Column(BigInteger)
    duration_seconds = Column(Float)
    width = Column(Integer)
    height = Column(Integer)
    fps = Column(Float)
    engine = Column(String(64), nullable=False, default="rea-video")
    engine_version = Column(String(32))
    status = Column(String(32), nullable=False, default="queued")  # queued|running|succeeded|failed|unavailable
    error_code = Column(String(64))
    error_message = Column(Text)
    diagnostics = Column(JSON, default=dict)
    result = Column(JSON, default=dict)
    options = Column(JSON, default=dict)
    created_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class StyleShot(Base):
    """One normalized shot from an analysis, bound to a template version."""

    __tablename__ = "style_shots"
    __table_args__ = (
        UniqueConstraint("analysis_id", "index", name="uq_style_shots_analysis_index"),
        Index("ix_style_shots_template", "template_id", "template_version_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("style_analyses.id", ondelete="CASCADE"), nullable=False)
    template_id = Column(UUID(as_uuid=True), ForeignKey("style_templates.id", ondelete="CASCADE"))
    template_version_id = Column(UUID(as_uuid=True), ForeignKey("style_template_versions.id", ondelete="CASCADE"))
    index = Column(Integer, nullable=False)
    label = Column(String(48))
    method = Column(String(48))
    confidence = Column(Float)
    start_seconds = Column(Float)
    end_seconds = Column(Float)
    duration_seconds = Column(Float)
    settings = Column(JSON, default=dict)
    captions = Column(JSON, default=list)
    prompts = Column(JSON, default=dict)
    required_inputs = Column(JSON, default=list)
    constraints = Column(JSON, default=list)
    unknowns = Column(JSON, default=list)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class StyleUnknown(Base):
    """An explicit gap/uncertainty in an analysis or generated spec."""

    __tablename__ = "style_unknowns"
    __table_args__ = (
        UniqueConstraint("analysis_id", "code", name="uq_style_unknowns_analysis_code"),
        Index("ix_style_unknowns_template", "template_id", "template_version_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    analysis_id = Column(UUID(as_uuid=True), ForeignKey("style_analyses.id", ondelete="CASCADE"), nullable=False)
    template_id = Column(UUID(as_uuid=True), ForeignKey("style_templates.id", ondelete="CASCADE"))
    template_version_id = Column(UUID(as_uuid=True), ForeignKey("style_template_versions.id", ondelete="CASCADE"))
    code = Column(String(64), nullable=False)
    category = Column(String(48), nullable=False, default="other")
    severity = Column(String(16), nullable=False, default="medium")  # low|medium|high
    question = Column(Text, nullable=False)
    evidence = Column(JSON, default=dict)
    status = Column(String(16), nullable=False, default="open")  # open|resolved
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


# Relationships declared after all classes exist.
Workflow.project = relationship("Project")
Workflow.executions = relationship("WorkflowExecution", back_populates="workflow")
Workflow.versions = relationship("WorkflowVersion", back_populates="workflow", order_by="WorkflowVersion.version")
WorkflowExecution.workflow = relationship("Workflow", back_populates="executions")
WorkflowVersion.workflow = relationship("Workflow", back_populates="versions")

# Style relationships. StyleTemplate/StyleTemplateVersion/StyleAnalysis have two FK
# paths between some pairs (template_id and template_version_id/analysis_id), so the
# pairs that are unambiguous use back_populates; the StyleTemplateVersion <->
# StyleAnalysis pair is intentionally left without a relationship (the FK columns are
# written explicitly and queried directly) to keep mapper configuration unambiguous.
StyleTemplate.versions = relationship(
    "StyleTemplateVersion",
    back_populates="template",
    order_by="StyleTemplateVersion.version",
)
StyleTemplateVersion.template = relationship("StyleTemplate", back_populates="versions")
StyleTemplate.analyses = relationship(
    "StyleAnalysis",
    back_populates="template",
)
StyleAnalysis.template = relationship("StyleTemplate", back_populates="analyses")
StyleAnalysis.shots = relationship(
    "StyleShot",
    back_populates="analysis",
    order_by="StyleShot.index",
)
StyleAnalysis.unknowns = relationship(
    "StyleUnknown",
    back_populates="analysis",
)
StyleShot.analysis = relationship("StyleAnalysis", back_populates="shots")
StyleUnknown.analysis = relationship("StyleAnalysis", back_populates="unknowns")

ContentItem.project = relationship("Project")
ContentItem.versions = relationship("ContentVersion", back_populates="content")
ContentItem.videos = relationship("VideoVersion", back_populates="content")
ContentVersion.content = relationship("ContentItem", back_populates="versions")
VideoVersion.content = relationship("ContentItem", back_populates="videos")
ProjectMember.project = relationship("Project", back_populates="members")
AuditLog.actor = relationship("User")
