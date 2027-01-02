"""Webhook endpoint management and delivery testing."""
from __future__ import annotations

import uuid
from typing import Any
from urllib.parse import urlparse

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import get_db
from ..deps import audit, current_user
from ..models import User, WebhookDelivery, WebhookEndpoint
from ..security import encrypt_secret, decrypt_secret
from ..services import webhooks as hooksvc

router = APIRouter(prefix="/api/webhooks", tags=["webhooks"])

EVENTS = {"render.completed", "render.failed", "publish.published", "publish.failed",
          "approval.approved", "approval.rejected", "content.scheduled"}


class EndpointIn(BaseModel):
    name: str | None = Field(default=None, max_length=160)
    url: str
    events: list[str] = Field(min_length=1)
    secret: str | None = None


class TestIn(BaseModel):
    endpoint_id: str | None = None


def _get(db, user: User, endpoint_id: uuid.UUID) -> WebhookEndpoint:
    row = db.get(WebhookEndpoint, endpoint_id)
    if row is None or row.org_id != user.org_id:
        raise HTTPException(404, {"code": "webhook_not_found"})
    return row


@router.get("")
def list_endpoints(user: User = Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(WebhookEndpoint).where(WebhookEndpoint.org_id == user.org_id)
                     .order_by(WebhookEndpoint.created_at)).all()
    return {"items": [{"id": str(r.id), "name": r.name, "url": r.url, "events": r.events,
                      "is_active": r.is_active, "created_at": r.created_at} for r in rows]}


@router.post("")
def create_endpoint(body: EndpointIn, request: Request, user: User = Depends(current_user), db=Depends(get_db)):
    unknown = set(body.events) - EVENTS
    if unknown:
        raise HTTPException(400, {"code": "unknown_event", "events": sorted(unknown)})
    name = (body.name or "").strip() or (urlparse(body.url).hostname or body.url)[:160] or "Webhook"
    row = WebhookEndpoint(org_id=user.org_id, name=name, url=body.url,
                         secret=encrypt_secret(body.secret or uuid.uuid4().hex),
                         events=body.events, is_active=True)
    db.add(row)
    db.flush()
    audit(db, user, "webhooks.create", "webhook_endpoint", row.id, str(user.org_id),
          {"name": name, "events": body.events}, request)
    db.commit()
    return {"id": str(row.id), "name": name, "status": "created"}


@router.post("/{endpoint_id}/test")
def test_endpoint(endpoint_id: str, request: Request, body: TestIn | None = None,
                  user: User = Depends(current_user), db=Depends(get_db)):
    try:
        endpoint = _get(db, user, uuid.UUID(endpoint_id))
        delivery = WebhookDelivery(endpoint_id=endpoint.id, event="test",
                                  payload={"ok": True, "message": "webhook test", "endpoint_id": str(endpoint.id)},
                                  status="pending", attempts=0)
        db.add(delivery)
        db.commit()
        hooksvc._deliver(db, delivery, max_attempts=1)
        db.refresh(delivery)
        return {"ok": delivery.status == "delivered", "status": delivery.status, "error": delivery.last_error}
    except ValueError:
        raise HTTPException(400, {"code": "invalid_id"})
    except HTTPException:
        raise
    except Exception as exc:  # noqa: BLE001
        raise HTTPException(502, {"code": "webhook_delivery_failed", "error": str(exc)[:500]}) from exc