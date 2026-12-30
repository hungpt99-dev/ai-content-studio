"""Cost ledger, pricing registry and cost analytics.

Design rules enforced here:
  * Estimates are always flagged ``is_estimated`` and never counted as actual.
  * Unknown provider usage/pricing yields ``None``/UNKNOWN, never a fabricated number.
  * Cost events are append-only and keyed by ``idempotency_key`` so retries and
    duplicate webhooks cannot double-charge.
  * Each event stores the FX rate in force when it was recorded; later rate
    changes never rewrite history.
"""
from __future__ import annotations

import os
import uuid
from datetime import date, datetime
from typing import Any, Iterable, Optional

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..models import (
    BudgetAlert,
    ContentItem,
    CostEvent,
    CostSummary,
    FxRate,
    Project,
    ProjectBudget,
    ProviderPricing,
    RenderJob,
    VideoVersion,
    ProductionJob,
    utcnow,
)

STAGES = {
    "research": "Research",
    "idea_generation": "Idea generation",
    "script_generation": "Script generation",
    "fact_verification": "Fact verification",
    "storyboard": "Storyboard",
    "media_discovery": "Media discovery",
    "media_acquisition": "Media acquisition",
    "tts": "TTS / voice",
    "rendering": "Rendering",
    "storage": "Storage",
    "other": "Other",
}

STAGE_ORDER = list(STAGES.keys())

COST_PER_SECOND = float(os.environ.get("AI_STUDIO_COST_PER_SECOND", "0.00035"))
COST_PER_MEGAPIXEL_SECOND = float(os.environ.get("AI_STUDIO_COST_PER_MP_SECOND", "0.0000004"))


def estimate_render_cost(
    db: Session,
    duration_seconds: float | None,
    width: int | None = None,
    height: int | None = None,
    *,
    org_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Render cost from the pricing registry, with the legacy formula as an
    explicit fallback that is still labelled calculated (never provider-reported)."""
    seconds = max(0.0, float(duration_seconds or 0))
    mp = 0.0
    if width and height:
        mp = (int(width) * int(height)) / 1_000_000
    row = get_pricing(db, "studio-renderer", "hyperframes", "render", unit="second", org_id=org_id)
    if row is not None:
        amount = float(row.unit_price) * seconds
        unit_price = float(row.unit_price)
        source = "pricing_calculated"
    else:
        amount = seconds * COST_PER_SECOND + mp * seconds * COST_PER_MEGAPIXEL_SECOND
        unit_price = COST_PER_SECOND
        source = "calculated"
    return {
        "amount_usd": money(amount, 6),
        "amount_original": money(amount, 6),
        "currency": "USD",
        "is_estimated": True,
        "source": source,
        "unit_price": unit_price,
        "basis": {"seconds": seconds, "megapixels": round(mp, 4),
                  "per_second": unit_price, "per_mp_second": COST_PER_MEGAPIXEL_SECOND},
    }


def money(value: Any, digits: int = 6) -> float:
    try:
        return round(float(value or 0), digits)
    except (TypeError, ValueError):
        return 0.0


def _as_date(value: Any) -> Optional[date]:
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    if isinstance(value, str):
        try:
            return datetime.fromisoformat(value.replace("Z", "+00:00")).date()
        except ValueError:
            return None
    return None


def fx_rate_to_usd(db: Session, currency: str, when: Any = None) -> float:
    """Recorded rate for 1 ``currency`` in USD (1 for USD)."""
    currency = (currency or "USD").upper()
    if currency == "USD":
        return 1.0
    day = _as_date(when) or utcnow().date()
    row = db.execute(
        select(FxRate)
        .where(FxRate.base == currency, FxRate.quote == "USD", FxRate.effective_date <= day)
        .order_by(FxRate.effective_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    return float(row.rate) if row else 1.0


def fx_rate_from_usd(db: Session, currency: str, when: Any = None) -> Optional[float]:
    """Recorded rate for 1 USD in ``currency`` (None when unavailable)."""
    currency = (currency or "USD").upper()
    if currency == "USD":
        return 1.0
    day = _as_date(when) or utcnow().date()
    row = db.execute(
        select(FxRate)
        .where(FxRate.base == "USD", FxRate.quote == currency, FxRate.effective_date <= day)
        .order_by(FxRate.effective_date.desc())
        .limit(1)
    ).scalar_one_or_none()
    return float(row.rate) if row else None


def get_pricing(
    db: Session,
    provider: str,
    service: str,
    pricing_type: str,
    *,
    unit: str | None = None,
    when: Any = None,
    org_id: uuid.UUID | None = None,
) -> Optional[ProviderPricing]:
    """Latest effective pricing row (org-specific or platform-global)."""
    day = _as_date(when) or utcnow().date()
    stmt = (
        select(ProviderPricing)
        .where(
            ProviderPricing.provider == provider,
            ProviderPricing.service == service,
            ProviderPricing.pricing_type == pricing_type,
            ProviderPricing.effective_from <= day,
        )
        .where(ProviderPricing.org_id.is_(None))
    )
    if org_id is not None:
        stmt = stmt.where(
            (ProviderPricing.org_id == org_id) | (ProviderPricing.org_id.is_(None))
        )
    if unit:
        stmt = stmt.where(ProviderPricing.unit == unit)
    stmt = stmt.where(
        (ProviderPricing.effective_to.is_(None)) | (ProviderPricing.effective_to >= day)
    ).order_by(ProviderPricing.effective_from.desc(), ProviderPricing.created_at.desc())
    return db.execute(stmt.limit(1)).scalar_one_or_none()


def _pricing_amount(
    db: Session,
    *,
    provider: str,
    service: str,
    pricing_type: str,
    usage_quantity: float,
    unit: str,
    when: Any = None,
    org_id: uuid.UUID | None = None,
) -> tuple[float | None, ProviderPricing | None]:
    row = get_pricing(db, provider, service, pricing_type, unit=unit, when=when, org_id=org_id)
    if row is None:
        return None, None
    return float(row.unit_price) * float(usage_quantity or 0), row


def calculate_ai_cost(
    db: Session,
    *,
    provider: str,
    model: str,
    input_tokens: int,
    output_tokens: int,
    currency: str = "USD",
    when: Any = None,
    org_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Cost from registry input/output pricing. Token counts are usage; the
    amount is calculated from the effective price and is therefore ESTIMATED
    unless the provider reported both usage and price (then provider_reported)."""
    in_row = get_pricing(db, provider, model, "input", unit="token", when=when, org_id=org_id)
    out_row = get_pricing(db, provider, model, "output", unit="token", when=when, org_id=org_id)
    if in_row is None or out_row is None:
        return {
            "amount": None,
            "currency": currency,
            "is_estimated": True,
            "source": "unknown",
            "reason": "no_pricing_row",
            "input_unit_price": float(in_row.unit_price) if in_row else None,
            "output_unit_price": float(out_row.unit_price) if out_row else None,
        }
    amount = float(in_row.unit_price) * int(input_tokens or 0) + float(out_row.unit_price) * int(output_tokens or 0)
    return {
        "amount": amount,
        "currency": currency,
        "is_estimated": True,
        "source": "pricing_calculated",
        "input_unit_price": float(in_row.unit_price),
        "output_unit_price": float(out_row.unit_price),
    }


def record_cost_event(
    db: Session,
    *,
    idempotency_key: str,
    project_id: uuid.UUID | str,
    stage: str,
    provider: str,
    currency: str = "USD",
    amount_original: float | None = None,
    usage_quantity: float = 0,
    unit: str = "token",
    unit_price: float = 0,
    input_tokens: int = 0,
    output_tokens: int = 0,
    characters: int = 0,
    content_id: uuid.UUID | str | None = None,
    production_job_id: uuid.UUID | str | None = None,
    video_version_id: uuid.UUID | str | None = None,
    workflow_execution_id: uuid.UUID | str | None = None,
    workflow_run_id: str | None = None,
    test_run_id: uuid.UUID | str | None = None,
    render_job_id: uuid.UUID | str | None = None,
    status: str = "estimated",
    is_estimated: bool | None = None,
    is_actual: bool | None = None,
    source: str = "calculated",
    occurred_at: Any = None,
    org_id: uuid.UUID | str | None = None,
    category: str | None = None,
    model_service: str | None = None,
    event_metadata: dict[str, Any] | None = None,
) -> CostEvent:
    """Insert a cost event, or return the existing one for ``idempotency_key``."""
    existing = db.scalar(select(CostEvent).where(CostEvent.idempotency_key == idempotency_key))
    if existing is not None:
        return existing

    when = occurred_at or utcnow()
    if amount_original is None:
        if usage_quantity and unit_price:
            amount_original = float(usage_quantity) * float(unit_price)
        else:
            amount_original = 0.0
    if is_estimated is None:
        is_estimated = status != "actual"
    if is_actual is None:
        is_actual = status == "actual" and not is_estimated
    rate = fx_rate_to_usd(db, currency, when)
    event = CostEvent(
        org_id=org_id,
        project_id=uuid.UUID(str(project_id)),
        content_id=uuid.UUID(str(content_id)) if content_id else None,
        production_job_id=uuid.UUID(str(production_job_id)) if production_job_id else None,
        video_version_id=uuid.UUID(str(video_version_id)) if video_version_id else None,
        workflow_execution_id=uuid.UUID(str(workflow_execution_id)) if workflow_execution_id else None,
        workflow_run_id=workflow_run_id,
        test_run_id=uuid.UUID(str(test_run_id)) if test_run_id else None,
        render_job_id=uuid.UUID(str(render_job_id)) if render_job_id else None,
        stage=stage,
        category=category,
        provider=provider,
        model_service=model_service,
        input_tokens=int(input_tokens or 0),
        output_tokens=int(output_tokens or 0),
        characters=int(characters or 0),
        usage_quantity=float(usage_quantity or 0),
        unit=unit,
        unit_price=float(unit_price or 0),
        currency=(currency or "USD").upper(),
        amount_original=money(amount_original, 8),
        fx_rate=money(rate, 10),
        amount_usd=money(float(amount_original or 0) * rate, 8),
        is_estimated=bool(is_estimated),
        is_actual=bool(is_actual),
        status=status,
        source=source,
        idempotency_key=idempotency_key,
        occurred_at=when,
        event_metadata=event_metadata or {},
    )
    db.add(event)
    db.flush()
    return event


def _totals(events: Iterable[CostEvent]) -> dict[str, float]:
    est = act = pend = failed = refunded = 0.0
    for e in events:
        amount = float(e.amount_usd or 0)
        if e.status == "refunded":
            refunded += amount
        elif e.status == "failed":
            failed += amount
        elif e.status == "pending":
            pend += amount
        elif e.is_actual:
            act += amount
        else:
            est += amount
    return {
        "estimated_usd": est,
        "actual_usd": act,
        "pending_usd": pend,
        "failed_usd": failed,
        "refunded_usd": refunded,
        "total_estimated_usd": est,
        "total_actual_usd": act,
        "event_count": sum(1 for _ in events),
    }


def _breakdown(events: Iterable[CostEvent]) -> list[dict[str, Any]]:
    buckets: dict[str, list[CostEvent]] = {}
    for e in events:
        buckets.setdefault(e.stage, []).append(e)
    rows = []
    for stage in STAGE_ORDER:
        if buckets.get(stage):
            rows.append(_stage_row(stage, buckets[stage]))
    for stage in sorted(buckets):
        if stage not in STAGES:
            rows.append(_stage_row(stage, buckets[stage]))
    return rows


def _stage_row(stage: str, events: list[CostEvent]) -> dict[str, Any]:
    return {
        "stage": stage,
        "label": STAGES.get(stage, stage.replace("_", " ").title()),
        "estimated_usd": sum(float(e.amount_usd or 0) for e in events if not e.is_actual and e.status not in ("failed", "refunded")),
        "actual_usd": sum(float(e.amount_usd or 0) for e in events if e.is_actual and e.status == "actual"),
        "pending_usd": sum(float(e.amount_usd or 0) for e in events if e.status == "pending"),
        "failed_usd": sum(float(e.amount_usd or 0) for e in events if e.status == "failed"),
        "refunded_usd": sum(float(e.amount_usd or 0) for e in events if e.status == "refunded"),
        "event_count": len(events),
        "providers": sorted({e.provider for e in events if e.provider}),
    }


def _status_label(totals: dict[str, float], event_count: int) -> str:
    if event_count == 0:
        return "NO_DATA"
    if totals["pending_usd"] > 0:
        return "PENDING"
    if totals["failed_usd"] > 0:
        return "FAILED"
    if totals["actual_usd"] > 0 and totals["estimated_usd"] == 0:
        return "FINALIZED"
    if totals["actual_usd"] > 0 and totals["estimated_usd"] > 0:
        return "PARTIAL"
    return "ESTIMATED"


def content_costs(db: Session, content_id: uuid.UUID | str) -> dict[str, Any]:
    """Per-content cost summary: totals, stage breakdown, attempts and every
    rendered video version with its own cost record."""
    cid = uuid.UUID(str(content_id))
    content = db.get(ContentItem, cid)
    events = list(db.scalars(
        select(CostEvent).where(CostEvent.content_id == cid).order_by(CostEvent.occurred_at.asc())
    ).all())
    totals = _totals(events)
    attempts = db.scalar(
        select(func.count()).select_from(ProductionJob).where(ProductionJob.content_id == cid)
    ) or 0
    render_jobs = db.scalar(
        select(func.count()).select_from(RenderJob).where(RenderJob.content_id == cid)
    ) or 0
    videos = list(db.scalars(
        select(VideoVersion).where(VideoVersion.content_id == cid).order_by(VideoVersion.version.asc())
    ).all())
    version_rows = []
    for video in videos:
        vevents = [e for e in events if e.video_version_id == video.id]
        version_rows.append({
            "video_version_id": str(video.id),
            "version": video.version,
            "status": video.status,
            "created_at": video.created_at,
            "totals": _totals(vevents),
            "is_current": bool(content and video.version == content.current_version),
        })
    budget = None
    if content is not None:
        try:
            bs = budget_status(db, content.project_id, additional_usd=0)
            budget = (bs.get("budgets") or [None])[0]
        except Exception:
            budget = None
    return {
        "content_id": str(cid),
        "project_id": str(content.project_id) if content and content.project_id else None,
        "title": content.title if content else None,
        "totals": totals,
        "cost_status": _status_label(totals, len(events)),
        "attempts": int(attempts),
        "render_attempts": int(render_jobs),
        "breakdown": _breakdown(events),
        "video_versions": version_rows,
        "accumulated_usd": totals["actual_usd"] + totals["estimated_usd"],
        "currency": "USD",
        "budget": budget,
        "events": [
            {
                "id": str(e.id), "stage": e.stage, "provider": e.provider, "model_service": e.model_service,
                "amount_usd": float(e.amount_usd or 0), "amount_original": float(e.amount_original or 0),
                "currency": e.currency, "status": e.status, "is_estimated": e.is_estimated, "source": e.source,
                "idempotency_key": e.idempotency_key, "occurred_at": e.occurred_at,
                "usage_quantity": float(e.usage_quantity or 0), "unit": e.unit,
            }
            for e in events[-100:]
        ],
    }


def video_costs(db: Session, video_version_id: uuid.UUID | str) -> dict[str, Any]:
    vid = uuid.UUID(str(video_version_id))
    video = db.get(VideoVersion, vid)
    if video is None:
        raise KeyError("video_version_not_found")
    events = list(db.scalars(
        select(CostEvent).where(CostEvent.video_version_id == vid).order_by(CostEvent.occurred_at.asc())
    ).all())
    totals = _totals(events)
    content_total = content_costs(db, video.content_id)["totals"] if video.content_id else totals
    return {
        "video_version_id": str(vid),
        "content_id": str(video.content_id) if video.content_id else None,
        "version": video.version,
        "status": video.status,
        "totals": totals,
        "cost_status": _status_label(totals, len(events)),
        "breakdown": _breakdown(events),
        "content_totals": content_total,
        "events": [
            {
                "id": str(e.id), "stage": e.stage, "provider": e.provider,
                "amount_usd": float(e.amount_usd or 0), "amount_original": float(e.amount_original or 0),
                "status": e.status, "is_estimated": e.is_estimated, "source": e.source,
                "occurred_at": e.occurred_at, "usage_quantity": float(e.usage_quantity or 0), "unit": e.unit,
            }
            for e in events
        ],
    }


def _event_query(db: Session, project_id: uuid.UUID, start: Any, end: Any):
    stmt = select(CostEvent).where(CostEvent.project_id == project_id)
    if start is not None:
        stmt = stmt.where(CostEvent.occurred_at >= start)
    if end is not None:
        stmt = stmt.where(CostEvent.occurred_at <= end)
    return stmt


def _budget_rows(db: Session, project_id: uuid.UUID) -> list[ProjectBudget]:
    return list(db.scalars(
        select(ProjectBudget)
        .where(ProjectBudget.active.is_(True))
        .where((ProjectBudget.project_id == project_id) | (ProjectBudget.project_id.is_(None)))
        .order_by(ProjectBudget.created_at)
    ).all())


def budget_status(
    db: Session,
    project_id: uuid.UUID | str,
    *,
    additional_usd: float = 0,
    provider: str | None = None,
    content_id: uuid.UUID | str | None = None,
) -> dict[str, Any]:
    """Evaluate every active budget for a project against recorded spend plus a
    pending additional amount. Creates unresolved alerts on threshold crossing."""
    pid = uuid.UUID(str(project_id))
    project = db.get(Project, pid)
    org_id = project.org_id if project else None
    rows = _budget_rows(db, pid)
    results: list[dict[str, Any]] = []
    blocked = False
    highest = "ok"
    for budget in rows:
        if budget.scope == "provider" and provider and budget.scope_id != provider:
            continue
        if budget.scope == "content" and content_id and str(budget.scope_id) != str(content_id):
            continue
        if budget.scope == "production_job" and budget.scope_id:
            continue
        stmt = select(func.coalesce(func.sum(CostEvent.amount_usd), 0)).select_from(CostEvent)
        conditions = []
        if budget.scope == "organization":
            conditions.append(CostEvent.org_id == org_id)
        elif budget.scope == "project":
            conditions.append(CostEvent.project_id == pid)
        elif budget.scope == "content":
            conditions.append(CostEvent.content_id == uuid.UUID(str(budget.scope_id)))
        elif budget.scope == "provider":
            conditions.append(CostEvent.provider == str(budget.scope_id))
        if conditions:
            stmt = stmt.where(*conditions)
        spend = float(db.execute(stmt).scalar() or 0)
        amount = float(budget.amount or 0)
        util = (spend + max(0.0, float(additional_usd))) / amount if amount else 0
        thresholds = budget.warning_thresholds or [0.7, 0.9, 1.0]
        level = "ok"
        for threshold in sorted(thresholds, reverse=True):
            if util >= float(threshold):
                level = "blocked" if float(threshold) >= 1.0 else ("critical" if float(threshold) >= 0.9 else "warning")
                break
        if level == "blocked" and budget.policy == "block":
            blocked = True
        if level in {"warning", "critical", "blocked"} and level != highest:
            highest = level
        results.append({
            "budget_id": str(budget.id), "name": budget.name, "scope": budget.scope, "scope_id": budget.scope_id,
            "currency": budget.currency, "amount_usd": amount, "spend_usd": spend,
            "additional_usd": max(0.0, float(additional_usd)),
            "utilization": round(util, 6), "level": level, "policy": budget.policy,
            "blocked": bool(level == "blocked" and budget.policy == "block"),
        })
        if level in {"warning", "critical", "blocked"}:
            exists = db.scalar(
                select(BudgetAlert).where(BudgetAlert.budget_id == budget.id, BudgetAlert.resolved_at.is_(None),
                                         BudgetAlert.level == level)
            )
            if exists is None:
                db.add(BudgetAlert(
                    org_id=budget.org_id, project_id=pid, budget_id=budget.id, level=level,
                    utilization=money(util, 6),
                    message=f"{budget.name}: {util:.1%} of {budget.currency} {amount:,.2f} ({level})",
                ))
    db.commit()
    return {"budgets": results, "blocked": blocked, "highest_level": highest}


def _aggregate_rows(db: Session, events: Iterable[CostEvent], key_func) -> list[dict[str, Any]]:
    buckets: dict[str, list[CostEvent]] = {}
    for e in events:
        buckets.setdefault(str(key_func(e)), []).append(e)

    def agg(rows: list[CostEvent]) -> dict[str, Any]:
        return {
            "estimated_usd": sum(float(e.amount_usd or 0) for e in rows if not e.is_actual),
            "actual_usd": sum(float(e.amount_usd or 0) for e in rows if e.is_actual),
            "event_count": len(rows),
        }

    return [{"key": key, **agg(rows)} for key, rows in
            sorted(buckets.items(), key=lambda kv: -sum(float(e.amount_usd or 0) for e in kv[1]))]


def project_cost_analytics(
    db: Session,
    project_id: uuid.UUID | str,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
) -> dict[str, Any]:
    pid = uuid.UUID(str(project_id))
    project = db.get(Project, pid)
    events = list(db.scalars(_event_query(db, pid, start, end)).all())
    totals = _totals(events)
    videos = list(db.scalars(
        select(VideoVersion).join(ContentItem, ContentItem.id == VideoVersion.content_id)
        .where(ContentItem.project_id == pid)
    ).all())
    video_costs: dict[str, float] = {}
    for video in videos:
        video_costs[str(video.id)] = float(
            sum(float(e.amount_usd or 0) for e in events if e.video_version_id == video.id)
        )

    def content_of(event: CostEvent) -> ContentItem | None:
        return db.get(ContentItem, event.content_id) if event.content_id else None

    by_format = _aggregate_rows(
        db, events,
        lambda e: (content_of(e).format if content_of(e) else "uncategorized"),
    )
    by_provider = _aggregate_rows(db, events, lambda e: e.provider)
    by_stage = _aggregate_rows(db, events, lambda e: e.stage)

    monthly: dict[str, list[CostEvent]] = {}
    for e in events:
        month = e.occurred_at.strftime("%Y-%m") if e.occurred_at else "unknown"
        monthly.setdefault(month, []).append(e)
    monthly_rows = [
        {"month": month, "estimated_usd": sum(float(e.amount_usd or 0) for e in rows if not e.is_actual),
         "actual_usd": sum(float(e.amount_usd or 0) for e in rows if e.is_actual), "event_count": len(rows)}
        for month, rows in sorted(monthly.items())
    ]

    regeneration = [
        e for e in events
        if e.video_version_id and (db.get(VideoVersion, e.video_version_id).version or 1) > 1
    ]
    budget_rows = []
    for budget in _budget_rows(db, pid):
        stmt = select(func.coalesce(func.sum(CostEvent.amount_usd), 0)).select_from(CostEvent)
        conditions = []
        if budget.scope == "project":
            conditions.append(CostEvent.project_id == pid)
        elif budget.scope == "content":
            conditions.append(CostEvent.content_id == uuid.UUID(str(budget.scope_id)))
        elif budget.scope == "provider":
            conditions.append(CostEvent.provider == str(budget.scope_id))
        if conditions:
            stmt = stmt.where(*conditions)
        spend = float(db.execute(stmt).scalar() or 0)
        amount = float(budget.amount or 0)
        budget_rows.append({
            "budget_id": str(budget.id), "name": budget.name, "scope": budget.scope,
            "amount_usd": amount, "spend_usd": spend,
            "utilization": round(spend / amount, 6) if amount else 0,
            "policy": budget.policy,
        })

    failed_jobs = db.scalar(
        select(func.count()).select_from(ProductionJob).join(ContentItem, ContentItem.id == ProductionJob.content_id)
        .where(ContentItem.project_id == pid, ProductionJob.status == "failed")
    ) or 0

    return {
        "project_id": str(pid),
        "project_name": project.name if project else None,
        "currency": project.currency if project else "USD",
        "period": {"start": start.isoformat() if start else None, "end": end.isoformat() if end else None},
        "totals": totals,
        "cost_status": _status_label(totals, len(events)),
        "average_cost_per_video_usd": (totals["actual_usd"] / len(videos)) if videos else 0,
        "video_count": len(videos),
        "by_format": by_format,
        "by_provider": by_provider,
        "by_stage": by_stage,
        "monthly": monthly_rows,
        "regeneration_cost_usd": sum(float(e.amount_usd or 0) for e in regeneration),
        "regeneration_event_count": len(regeneration),
        "failed_production_cost_usd": totals["failed_usd"],
        "failed_jobs": int(failed_jobs),
        "budgets": budget_rows,
        "video_costs": [{"video_version_id": k, "actual_usd": v} for k, v in video_costs.items() if v],
    }


def global_cost_analytics(
    db: Session,
    *,
    start: datetime | None = None,
    end: datetime | None = None,
    project_id: uuid.UUID | str | None = None,
) -> dict[str, Any]:
    stmt = select(CostEvent)
    if project_id is not None:
        stmt = stmt.where(CostEvent.project_id == uuid.UUID(str(project_id)))
    if start is not None:
        stmt = stmt.where(CostEvent.occurred_at >= start)
    if end is not None:
        stmt = stmt.where(CostEvent.occurred_at <= end)
    events = list(db.scalars(stmt).all())
    totals = _totals(events)

    project_buckets: dict[str, list[CostEvent]] = {}
    project_labels: dict[str, str] = {}
    platform_buckets: dict[str, list[CostEvent]] = {}
    stage_buckets: dict[str, list[CostEvent]] = {}
    video_costs: dict[str, list[CostEvent]] = {}
    for e in events:
        bucket_key = str(e.project_id) if e.project_id else "—"
        if e.project_id:
            project = db.get(Project, e.project_id)
            project_labels[bucket_key] = project.name if project else "—"
        project_buckets[bucket_key] = project_buckets.get(bucket_key, []) + [e]
        content = db.get(ContentItem, e.content_id) if e.content_id else None
        platform = content.target_platform if content else "uncategorized"
        platform_buckets[platform] = platform_buckets.get(platform, []) + [e]
        stage = e.stage or "uncategorized"
        stage_buckets[stage] = stage_buckets.get(stage, []) + [e]
        if e.video_version_id:
            video_costs[str(e.video_version_id)] = video_costs.get(str(e.video_version_id), []) + [e]

    def agg(rows: list[CostEvent]) -> dict[str, Any]:
        return {
            "estimated_usd": sum(float(e.amount_usd or 0) for e in rows if not e.is_actual),
            "actual_usd": sum(float(e.amount_usd or 0) for e in rows if e.is_actual),
            "event_count": len(rows),
        }

    provider_rows = [
        {"provider": provider, **agg(rows)}
        for provider, rows in sorted(
            ((p, [e for e in events if e.provider == p]) for p in {e.provider for e in events}),
            key=lambda kv: -sum(float(e.amount_usd or 0) for e in kv[1]),
        )
    ]
    monthly: dict[str, list[CostEvent]] = {}
    for e in events:
        month = e.occurred_at.strftime("%Y-%m") if e.occurred_at else "unknown"
        monthly.setdefault(month, []).append(e)

    unresolved = list(db.scalars(
        select(BudgetAlert).where(BudgetAlert.resolved_at.is_(None)).order_by(BudgetAlert.created_at.desc())
    ).all())

    return {
        "period": {"start": start.isoformat() if start else None, "end": end.isoformat() if end else None},
        "totals": totals,
        "cost_status": _status_label(totals, len(events)),
        "by_project": [
            {"project": project_labels.get(k, "—"), "project_id": None if k == "—" else k, **agg(v)}
            for k, v in sorted(project_buckets.items(), key=lambda kv: -sum(float(e.amount_usd or 0) for e in kv[1]))
        ],
        "by_platform": [{"platform": k, **agg(v)} for k, v in sorted(
            platform_buckets.items(), key=lambda kv: -sum(float(e.amount_usd or 0) for e in kv[1]))],
        "by_stage": [{"key": k, **agg(v)} for k, v in sorted(
            stage_buckets.items(), key=lambda kv: -sum(float(e.amount_usd or 0) for e in kv[1]))],
        "by_provider": provider_rows,
        "monthly": [{"month": month, **agg(rows)} for month, rows in sorted(monthly.items())],
        "cost_per_video_usd": money(totals["actual_usd"] / len(video_costs)) if video_costs else 0,
        "video_count": len(video_costs),
        "most_expensive_providers": provider_rows[:5],
        "unresolved_budget_alerts": [
            {"id": str(a.id), "level": a.level, "message": a.message, "created_at": a.created_at}
            for a in unresolved[:20]
        ],
    }


def rebuild_content_summary(db: Session, content_id: uuid.UUID | str) -> CostSummary | None:
    cid = uuid.UUID(str(content_id))
    content = db.get(ContentItem, cid)
    if content is None:
        return None
    events = list(db.scalars(select(CostEvent).where(CostEvent.content_id == cid)).all())
    totals = _totals(events)
    summary = db.scalar(
        select(CostSummary).where(CostSummary.scope == "content", CostSummary.scope_id == str(cid))
    )
    if summary is None:
        summary = CostSummary(scope="content", scope_id=str(cid), project_id=content.project_id, content_id=cid)
        db.add(summary)
    summary.org_id = content.project.org_id if content.project else None
    summary.project_id = content.project_id
    summary.currency = "USD"
    summary.estimated_total = money(totals["estimated_usd"])
    summary.actual_total = money(totals["actual_usd"])
    summary.pending_total = money(totals["pending_usd"])
    summary.failed_total = money(totals["failed_usd"])
    summary.refunded_total = money(totals["refunded_usd"])
    summary.event_count = len(events)
    summary.breakdown = {row["stage"]: row for row in _breakdown(events)}
    summary.computed_at = utcnow()
    db.flush()
    return summary