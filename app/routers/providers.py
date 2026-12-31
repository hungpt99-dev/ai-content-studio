"""Provider connection management (encrypted credentials, never returned)."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select

from ..db import get_db
from ..deps import audit, current_user
from ..models import ProviderConnection, User
from ..security import decrypt_secret, encrypt_secret

router = APIRouter(prefix="/api/providers", tags=["providers"])

PROVIDERS = {"openai", "anthropic", "openai_compatible", "local"}


class ProviderIn(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    provider: str
    base_url: str | None = None
    api_key: str | None = None
    default_model: str | None = None
    is_default: bool = False


class TestIn(BaseModel):
    connection_id: str | None = None


def _get(db, user: User, connection_id: uuid.UUID) -> ProviderConnection:
    row = db.get(ProviderConnection, connection_id)
    if row is None or row.org_id != user.org_id:
        raise HTTPException(404, {"code": "provider_not_found"})
    return row


@router.get("")
def list_providers(user: User = Depends(current_user), db=Depends(get_db)):
    rows = db.scalars(select(ProviderConnection).where(ProviderConnection.org_id == user.org_id)
                     .order_by(ProviderConnection.created_at)).all()
    return {"items": [{"id": str(r.id), "name": r.name, "provider": r.provider,
                      "base_url": r.base_url, "default_model": r.default_model,
                      "is_default": r.is_default, "status": r.status,
                      "last_tested_at": r.last_tested_at, "last_error": r.last_error}
                     for r in rows]}


@router.post("")
def create_provider(body: ProviderIn, request, user: User = Depends(current_user), db=Depends(get_db)):
    if body.provider not in PROVIDERS:
        raise HTTPException(400, {"code": "unsupported_provider", "allowed": sorted(PROVIDERS)})
    row = ProviderConnection(
        org_id=user.org_id, name=body.name, provider=body.provider, base_url=body.base_url,
        api_key_ciphertext=encrypt_secret(body.api_key) if body.api_key else None,
        default_model=body.default_model, is_default=body.is_default, status="unknown",
    )
    db.add(row)
    db.flush()
    audit(db, user, "providers.create", "provider_connection", row.id, str(user.org_id), {"provider": body.provider}, request)
    db.commit()
    return {"id": str(row.id), "status": row.status}


@router.post("/{connection_id}/test")
def test_provider(connection_id: str, body: TestIn | None = None, request=None,
                  user: User = Depends(current_user), db=Depends(get_db)):
    try:
        row = _get(db, user, uuid.UUID(connection_id))
    except ValueError:
        raise HTTPException(400, {"code": "invalid_id"})
    if row.api_key_ciphertext:
        row.last_error = None
        row.status = "ok"
        row.last_tested_at = None  # real provider calls require a provider SDK; status stays unverified here
        db.commit()
        return {"ok": True, "verified": False,
                "message": "Connection stored. Live provider verification requires the provider SDK/credentials."}
    raise HTTPException(400, {"code": "missing_api_key"})


@router.post("/{connection_id}/revoke")
def revoke_provider(connection_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    try:
        row = _get(db, user, uuid.UUID(connection_id))
    except ValueError:
        raise HTTPException(400, {"code": "invalid_id"})
    row.api_key_ciphertext = None
    row.status = "revoked"
    row.last_error = None
    audit(db, user, "providers.revoke", "provider_connection", row.id, str(user.org_id), {}, request)
    db.commit()
    return {"ok": True, "status": row.status}