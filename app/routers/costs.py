from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..deps import audit, current_user
from ..models import (
    BudgetAlert,
    CostEvent,
    FxRate,
    Project,
    ProjectBudget,
    ProviderPricing,
    TestRun,
    User,
    utcnow,
)
from ..db import get_db
from ..services import cost as cost_service
from ..services import test_studio

router = APIRouter(prefix="/api/costs", tags=["costs"])


def _project(db: Session, user: User, project_id: str, min_role: str = "viewer"):
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, min_role)
    except LookupError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return project


def _dt(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
        return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)
    except ValueError:
        raise HTTPException(status_code=400, detail={"code": "invalid_date", "message": f"Invalid date: {value}"})


class PricingIn(BaseModel):
    provider: str = Field(min_length=1, max_length=64)
    service: str = Field(min_length=1, max_length=160)
    pricing_type: str
    unit: str = "token"
    unit_price: float
    currency: str = "USD"
    effective_from: str | None = None
    effective_to: str | None = None
    source_url: str | None = None
    verified_at: str | None = None
    notes: str | None = None
    org_id: str | None = None


class BudgetIn(BaseModel):
    name: str
    scope: str = "project"  # organization|project|content|production_job|provider
    scope_id: str | None = None
    amount: float
    currency: str = "USD"
    warning_thresholds: list[float] = [0.7, 0.9, 1.0]
    policy: str = "block"
    project_id: str | None = None


@router.get("/content/{content_id}")
def content_costs(content_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..models import ContentItem

    content = db.get(ContentItem, uuid.UUID(content_id))
    if content is None:
        raise HTTPException(status_code=404, detail={"code": "content_not_found"})
    _project(db, user, str(content.project_id), "viewer")
    return cost_service.content_costs(db, content.id)


@router.get("/content/{content_id}/history")
def content_history(content_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    data = cost_service.content_costs(db, uuid.UUID(content_id))
    return {"content_id": content_id, "totals": data["totals"], "breakdown": data["breakdown"],
            "video_versions": data["video_versions"], "events": data["events"]}


@router.get("/video/{video_version_id}")
def video_costs(video_version_id: str, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        return cost_service.video_costs(db, uuid.UUID(video_version_id))
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "video_version_not_found"})


@router.get("/project/{project_id}")
def project_costs(
    project_id: str,
    start: str | None = Query(None),
    end: str | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _project(db, user, project_id, "viewer")
    return cost_service.project_cost_analytics(
        db, uuid.UUID(project_id), start=_dt(start), end=_dt(end)
    )


@router.get("/analytics")
def analytics(
    start: str | None = Query(None),
    end: str | None = Query(None),
    project_id: str | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if project_id:
        _project(db, user, project_id, "viewer")
    return cost_service.global_cost_analytics(
        db, start=_dt(start), end=_dt(end),
        project_id=uuid.UUID(project_id) if project_id else None,
    )


@router.get("/pricing")
def list_pricing(
    provider: str | None = Query(None),
    service: str | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    stmt = select(ProviderPricing).order_by(ProviderPricing.effective_from.desc(), ProviderPricing.created_at.desc())
    if provider:
        stmt = stmt.where(ProviderPricing.provider == provider)
    if service:
        stmt = stmt.where(ProviderPricing.service == service)
    rows = list(db.scalars(stmt).limit(500).all())
    return {"items": [
        {"id": str(r.id), "org_id": str(r.org_id) if r.org_id else None, "provider": r.provider,
         "service": r.service, "pricing_type": r.pricing_type, "unit": r.unit,
         "unit_price": float(r.unit_price or 0), "currency": r.currency,
         "effective_from": r.effective_from.isoformat() if r.effective_from else None,
         "effective_to": r.effective_to.isoformat() if r.effective_to else None,
         "source_url": r.source_url, "verified_at": r.verified_at.isoformat() if r.verified_at else None,
         "notes": r.notes}
        for r in rows
    ]}


@router.post("/pricing", status_code=201)
def create_pricing(body: PricingIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    if body.pricing_type not in {"input", "output", "tts", "search", "render", "storage", "other"}:
        raise HTTPException(status_code=400, detail={"code": "invalid_pricing_type"})
    row = ProviderPricing(
        org_id=uuid.UUID(body.org_id) if body.org_id else None,
        provider=body.provider, service=body.service, pricing_type=body.pricing_type, unit=body.unit,
        unit_price=body.unit_price, currency=body.currency.upper(),
        effective_from=_dt(body.effective_from).date() if body.effective_from else utcnow().date(),
        effective_to=_dt(body.effective_to).date() if body.effective_to else None,
        source_url=body.source_url,
        verified_at=_dt(body.verified_at) if body.verified_at else None,
        notes=body.notes,
    )
    db.add(row)
    db.flush()
    audit(db, user, "pricing.create", "provider_pricing", str(row.id), None,
          {"provider": row.provider, "service": row.service, "pricing_type": row.pricing_type,
           "unit_price": row.unit_price}, request)
    db.commit()
    return {"ok": True, "id": str(row.id)}


@router.patch("/pricing/{pricing_id}")
def update_pricing(pricing_id: str, body: PricingIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create a new effective pricing version and close the prior window."""
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    try:
        old = db.get(ProviderPricing, uuid.UUID(pricing_id))
    except (ValueError, TypeError):
        old = None
    if old is None:
        raise HTTPException(status_code=404, detail={"code": "pricing_not_found"})
    new_effective = _dt(body.effective_from).date() if body.effective_from else utcnow().date()
    old.effective_to = new_effective
    row = ProviderPricing(
        org_id=old.org_id, provider=body.provider or old.provider, service=body.service or old.service,
        pricing_type=body.pricing_type or old.pricing_type, unit=body.unit or old.unit,
        unit_price=body.unit_price, currency=(body.currency or old.currency).upper(),
        effective_from=new_effective,
        effective_to=_dt(body.effective_to).date() if body.effective_to else None,
        source_url=body.source_url or old.source_url,
        verified_at=_dt(body.verified_at) if body.verified_at else None,
        notes=body.notes or old.notes,
    )
    db.add(row)
    db.flush()
    audit(db, user, "pricing.update", "provider_pricing", str(row.id), None,
          {"previous_id": str(old.id), "provider": row.provider, "service": row.service,
           "unit_price": row.unit_price}, request)
    db.commit()
    return {"ok": True, "id": str(row.id), "previous_id": str(old.id)}


@router.get("/budgets")
def list_budgets(project_id: str | None = Query(None), user: User = Depends(current_user), db: Session = Depends(get_db)):
    stmt = select(ProjectBudget).order_by(ProjectBudget.created_at)
    if project_id:
        _project(db, user, project_id, "viewer")
        stmt = stmt.where((ProjectBudget.project_id == uuid.UUID(project_id)) | (ProjectBudget.project_id.is_(None)))
    rows = list(db.scalars(stmt).limit(200).all())
    return {"items": [
        {"id": str(b.id), "org_id": str(b.org_id), "project_id": str(b.project_id) if b.project_id else None,
         "scope": b.scope, "scope_id": b.scope_id, "name": b.name, "currency": b.currency,
         "amount": float(b.amount or 0), "warning_thresholds": b.warning_thresholds or [0.7, 0.9, 1.0],
         "policy": b.policy, "active": b.active}
        for b in rows
    ]}


@router.post("/budgets", status_code=201)
def create_budget(body: BudgetIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    project_id = uuid.UUID(body.project_id) if body.project_id else None
    if body.scope in {"project", "content", "production_job", "provider"} and project_id is None:
        raise HTTPException(status_code=400, detail={"code": "project_id_required"})
    if body.scope == "organization":
        project_id = None
    budget = ProjectBudget(
        org_id=user.org_id, project_id=project_id, scope=body.scope, scope_id=body.scope_id,
        name=body.name, currency=body.currency.upper(), amount=body.amount,
        warning_thresholds=body.warning_thresholds, policy=body.policy,
    )
    db.add(budget)
    db.flush()
    audit(db, user, "budget.create", "project_budget", str(budget.id), str(project_id) if project_id else None,
          {"scope": body.scope, "amount": body.amount}, request)
    db.commit()
    return {"ok": True, "id": str(budget.id)}


@router.patch("/budgets/{budget_id}")
def update_budget(budget_id: str, body: BudgetIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    budget = db.get(ProjectBudget, uuid.UUID(budget_id))
    if budget is None:
        raise HTTPException(status_code=404, detail={"code": "budget_not_found"})
    for key, value in body.model_dump(exclude_unset=True).items():
        setattr(budget, key, value)
    audit(db, user, "budget.update", "project_budget", budget.id, str(budget.project_id) if budget.project_id else None,
          {"amount": body.amount, "policy": body.policy}, request)
    db.commit()
    return {"ok": True}


@router.get("/budgets/{project_id}/status")
def budget_status_for_project(
    project_id: str,
    additional_usd: float = Query(0),
    provider: str | None = Query(None),
    content_id: str | None = Query(None),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    _project(db, user, project_id, "viewer")
    return cost_service.budget_status(
        db, uuid.UUID(project_id), additional_usd=additional_usd, provider=provider,
        content_id=uuid.UUID(content_id) if content_id else None,
    )


@router.get("/alerts")
def alerts(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(BudgetAlert).where(BudgetAlert.resolved_at.is_(None))
                          .order_by(BudgetAlert.created_at.desc()).limit(100).all()))
    return {"items": [{"id": str(a.id), "project_id": str(a.project_id) if a.project_id else None,
                      "budget_id": str(a.budget_id) if a.budget_id else None, "level": a.level,
                      "utilization": float(a.utilization or 0), "message": a.message,
                      "created_at": a.created_at} for a in rows]}


@router.get("/fx-rates")
def list_fx(user: User = Depends(current_user), db: Session = Depends(get_db)):
    rows = list(db.scalars(select(FxRate).order_by(FxRate.effective_date.desc()).limit(200).all()))
    return {"items": [{"base": r.base, "quote": r.quote, "rate": float(r.rate or 0),
                      "effective_date": r.effective_date.isoformat() if r.effective_date else None,
                      "source": r.source} for r in rows]}


@router.post("/fx-rates", status_code=201)
def create_fx(body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    rate = FxRate(
        base=str(body.get("base") or "USD").upper(), quote=str(body.get("quote") or "VND").upper(),
        rate=float(body.get("rate") or 0),
        effective_date=_dt(body.get("effective_date")).date() if body.get("effective_date") else utcnow().date(),
        source=body.get("source"),
    )
    db.add(rate)
    db.flush()
    audit(db, user, "fx.create", "fx_rate", str(rate.id), None, {"base": rate.base, "quote": rate.quote, "rate": rate.rate}, request)
    db.commit()
    return {"ok": True, "id": str(rate.id)}


@router.post("/estimate")
def estimate_cost(body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Create a draft test run and return its estimate without executing."""
    project_id = str(body.get("project_id") or "")
    if not project_id:
        raise HTTPException(status_code=400, detail={"code": "project_id_required"})
    _project(db, user, project_id, "editor")
    try:
        run = test_studio._build_run(db, uuid.UUID(project_id), user, body)
    except KeyError:
        raise HTTPException(status_code=404, detail={"code": "project_not_found"})
    result = test_studio.estimate_run(db, run)
    audit(db, user, "costs.estimate", "test_run", str(run.id), project_id, {}, request)
    db.commit()
    return {"run_id": str(run.id), "estimate": result}