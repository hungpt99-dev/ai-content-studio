"""Production-run and callback persistence for the n8n-driven pipeline.

These tables sit alongside the existing workflow/render models. They are intentionally
additive: the old app workflow engine remains available for rollback, while new runs use
n8n and these records as the run ledger.

Security rules encoded here:
- Never store n8n/AI provider secrets in these rows.
- Callbacks are signed by n8n and de-duplicated by delivery_id.
- Approval/publish decisions are never accepted from a callback payload; they are recorded
  separately by an authorized Studio user and then sent back to n8n.
"""
from __future__ import annotations

import uuid

from sqlalchemy import Boolean, Column, DateTime, Float, ForeignKey, Index, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship

from .models import Base, utcnow


class ProductionRun(Base):
    __tablename__ = "production_runs"
    __table_args__ = (
        UniqueConstraint("idempotency_key", name="uq_production_run_idempotency"),
        Index("ix_production_runs_project_status", "project_id", "status"),
        Index("ix_production_runs_content", "content_id", "created_at"),
        Index("ix_production_runs_n8n_exec", "n8n_execution_id"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    org_id = Column(UUID(as_uuid=True), ForeignKey("organizations.id", ondelete="CASCADE"), nullable=False)
    project_id = Column(UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False)
    content_id = Column(UUID(as_uuid=True), ForeignKey("content_items.id", ondelete="CASCADE"), nullable=False)

    # n8n provenance: the exact workflow/version and content/template versions used.
    n8n_workflow_id = Column(String(120))
    n8n_workflow_name = Column(String(240))
    n8n_workflow_version = Column(String(64))
    n8n_workflow_checksum = Column(String(128))
    n8n_execution_id = Column(String(120))
    n8n_executed_at = Column(DateTime(timezone=True))

    template_id = Column(UUID(as_uuid=True))
    template_version = Column(String(64), default="1.0.0")
    content_version_id = Column(UUID(as_uuid=True))
    topic = Column(Text)
    assets = Column(JSON, default=list)

    status = Column(String(48), nullable=False, default="queued")
    # queued|running|awaiting_approval|succeeded|failed|cancelled|blocked
    attempt = Column(Integer, default=1, nullable=False)
    parent_run_id = Column(UUID(as_uuid=True), ForeignKey("production_runs.id", ondelete="SET NULL"))
    current_step = Column(String(120))
    error = Column(Text)
    trigger_type = Column(String(48), default="manual")
    idempotency_key = Column(String(160), nullable=False)
    requested_by = Column(UUID(as_uuid=True), ForeignKey("users.id"))
    callback_token = Column(String(120), nullable=False, unique=True)

    cost_estimated_usd = Column(Float, default=0.0, nullable=False)
    cost_actual_usd = Column(Float, default=0.0, nullable=False)

    queued_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)

    steps = relationship("ProductionRunStep", back_populates="run", cascade="all, delete-orphan", order_by="ProductionRunStep.order_index")
    callbacks = relationship("CallbackEvent", back_populates="run", cascade="all, delete-orphan")


class ProductionRunStep(Base):
    __tablename__ = "production_run_steps"
    __table_args__ = (
        UniqueConstraint("run_id", "step_key", "attempt", name="uq_production_run_step"),
        Index("ix_production_run_steps_run", "run_id", "order_index"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id = Column(UUID(as_uuid=True), ForeignKey("production_runs.id", ondelete="CASCADE"), nullable=False)
    order_index = Column(Integer, nullable=False, default=0)
    step_key = Column(String(120), nullable=False)
    step_name = Column(String(240))
    step_type = Column(String(64))
    status = Column(String(48), nullable=False, default="pending")
    # pending|running|succeeded|failed|skipped|waiting|blocked|cancelled
    attempt = Column(Integer, default=1, nullable=False)
    n8n_node_id = Column(String(240))
    input_data = Column(JSON, default=dict)
    output_data = Column(JSON, default=dict)
    error = Column(Text)
    cost_usd = Column(Float, default=0.0, nullable=False)
    started_at = Column(DateTime(timezone=True))
    finished_at = Column(DateTime(timezone=True))
    duration_ms = Column(Integer)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)

    run = relationship("ProductionRun", back_populates="steps")


class CallbackEvent(Base):
    __tablename__ = "callback_events"
    __table_args__ = (
        UniqueConstraint("delivery_id", name="uq_callback_delivery"),
        Index("ix_callback_events_run", "run_id", "received_at"),
    )

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    run_id = Column(UUID(as_uuid=True), ForeignKey("production_runs.id", ondelete="SET NULL"))
    delivery_id = Column(String(160), nullable=False)
    event = Column(String(120), nullable=False)
    payload = Column(JSON, default=dict)
    signature_valid = Column(Boolean, default=False, nullable=False)
    received_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    processed_at = Column(DateTime(timezone=True))
    error = Column(Text)

    run = relationship("ProductionRun", back_populates="callbacks")
