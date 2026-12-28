"""Administration: audit trail, users, provider connections, integration status."""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user
from ..models import (
    AuditLog,
    Project,
    ProviderConnection,
    User,
)
from ..security import ROLE_RANK, encrypt_secret, hash_password, verify_password
from ..services.integrations import n8n_recent_executions

router = APIRouter(prefix="/api/system", tags=["system"])


def _require_admin(user: User):
    if user.global_role not in ("owner", "admin"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role", "message": "Owner or administrator only"})


class UserIn(BaseModel):
    email: str
    password: str = Field(min_length=10)
    display_name: str
    global_role: str = "viewer"


class ProviderIn(BaseModel):
    name: str
    provider: str
    base_url: str | None = None
    api_key: str | None = None
    default_model: str | None = None
    is_default: bool = False


@router.get("/audit")
def audit_logs(project_id: str | None = None, action: str | None = None, limit: int = Query(100, ge=1, le=500),
               user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    stmt = select(AuditLog).order_by(AuditLog.created_at.desc()).limit(limit)
    if project_id:
        stmt = stmt.where(AuditLog.project_id == uuid.UUID(project_id))
    if action:
        stmt = stmt.where(AuditLog.action == action)
    rows = db.execute(stmt).scalars().all()
    return {"items": [
        {"id": str(a.id), "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
         "project_id": str(a.project_id) if a.project_id else None, "actor_id": str(a.actor_id) if a.actor_id else None,
         "actor_display": a.actor.display_name if a.actor else None, "details": a.details or {},
         "ip": a.ip, "created_at": a.created_at}
        for a in rows
    ]}


@router.get("/users")
def list_users(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    rows = db.scalars(select(User).where(User.org_id == user.org_id).order_by(User.created_at)).all()
    return {"items": [{"id": str(u.id), "email": u.email, "display_name": u.display_name,
                      "global_role": u.global_role, "is_active": u.is_active, "created_at": u.created_at,
                      "last_login_at": u.last_login_at} for u in rows]}


@router.post("/users", status_code=201)
def create_user(body: UserIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    if body.global_role not in ROLE_RANK:
        raise HTTPException(status_code=400, detail={"code": "invalid_role"})
    if db.scalar(select(User).where(User.email == body.email.lower())):
        raise HTTPException(status_code=409, detail={"code": "email_exists"})
    user_row = User(org_id=user.org_id, email=body.email.lower(), password_hash=hash_password(body.password),
                    display_name=body.display_name, global_role=body.global_role)
    db.add(user_row)
    audit(db, user, "user.create", "user", user_row.id, None, {"global_role": body.global_role}, request)
    db.commit()
    return {"id": str(user_row.id)}


class UserUpdate(BaseModel):
    global_role: str | None = None
    is_active: bool | None = None


@router.patch("/users/{user_id}")
def update_user(user_id: str, body: UserUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    target = db.get(User, uuid.UUID(user_id))
    if target is None or target.org_id != user.org_id:
        raise HTTPException(status_code=404, detail={"code": "user_not_found"})
    if body.global_role is not None:
        if body.global_role not in ROLE_RANK:
            raise HTTPException(status_code=400, detail={"code": "invalid_role"})
        target.global_role = body.global_role
    if body.is_active is not None:
        target.is_active = body.is_active
    audit(db, user, "user.update", "user", target.id, None, body.model_dump(exclude_unset=True), request)
    db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}")
def delete_user(user_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    target = db.get(User, uuid.UUID(user_id))
    if target is None or target.org_id != user.org_id:
        raise HTTPException(status_code=404, detail={"code": "user_not_found"})
    if target.id == user.id:
        raise HTTPException(status_code=400, detail={"code": "cannot_delete_self"})
    target.is_active = False
    audit(db, user, "user.disable", "user", target.id, None, {}, request)
    db.commit()
    return {"ok": True}


@router.get("/providers")
def list_providers(user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    rows = db.scalars(select(ProviderConnection).where(ProviderConnection.org_id == user.org_id)
                     .order_by(ProviderConnection.created_at)).all()
    return {"items": [
        {"id": str(p.id), "name": p.name, "provider": p.provider, "base_url": p.base_url,
         "default_model": p.default_model, "is_default": p.is_default, "status": p.status,
         "last_tested_at": p.last_tested_at, "last_error": p.last_error,
         "has_api_key": bool(p.api_key_ciphertext), "created_at": p.created_at}
        for p in rows
    ]}


@router.post("/providers", status_code=201)
def create_provider(body: ProviderIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    if body.is_default:
        for p in db.scalars(select(ProviderConnection).where(ProviderConnection.org_id == user.org_id)).all():
            p.is_default = False
    row = ProviderConnection(
        org_id=user.org_id, name=body.name, provider=body.provider, base_url=body.base_url,
        api_key_ciphertext=encrypt_secret(body.api_key) if body.api_key else None,
        default_model=body.default_model, is_default=body.is_default, status="unknown",
    )
    db.add(row)
    audit(db, user, "provider.create", "provider_connection", row.id, None, {"name": body.name, "provider": body.provider}, request)
    db.commit()
    return {"id": str(row.id)}


class ProviderTestIn(BaseModel):
    base_url: str | None = None
    api_key: str | None = None
    model: str | None = None


@router.post("/providers/{provider_id}/test")
def test_provider(provider_id: str, body: ProviderTestIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    _require_admin(user)
    row = db.get(ProviderConnection, uuid.UUID(provider_id))
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "provider_not_found"})
    from ..security import decrypt_secret

    api_key = body.api_key or (decrypt_secret(row.api_key_ciphertext) if row.api_key_ciphertext else None)
    base_url = body.base_url or row.base_url or "https://api.openai.com/v1"
    model = body.model or row.default_model
    if not api_key:
        row.status = "error"
        row.last_error = "missing_api_key"
        db.commit()
        raise HTTPException(status_code=400, detail={"code": "missing_api_key"})
    try:
        req = urllib.request.Request(
            f"{base_url.rstrip('/')}/models",
            method="GET",
            headers={"Authorization": f"Bearer {api_key}"},
        )
        with urllib.request.urlopen(req, timeout=15) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
        row.status = "ok"
        row.last_error = None
        row.last_tested_at = datetime.now(timezone.utc)
        db.commit()
        return {"ok": True, "models": len(data.get("data", []))}
    except urllib.error.HTTPError as exc:
        row.status = "error"
        row.last_error = f"http_{exc.code}"
        db.commit()
        raise HTTPException(status_code=502, detail={"code": "provider_test_failed", "detail": f"HTTP {exc.code}"})
    except Exception as exc:
        row.status = "error"
        row.last_error = str(exc)[:500]
        db.commit()
        raise HTTPException(status_code=502, detail={"code": "provider_unreachable", "detail": str(exc)[:500]})


@router.get("/status")
def status(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Integration health. Never returns secrets."""
    from ..services.integrations import RENDERS_DIR, probe_media

    renderer_ok = os.path.exists("/etc/top5-render/token") and os.path.exists("/opt/top5-render/renders")
    mpt_tasks = _mpt_tasks()
    executions = n8n_recent_executions(5)
    return {
        "database": "up",
        "renderer": {"configured": renderer_ok, "renders_dir": str(RENDERS_DIR) if RENDERS_DIR.exists() else None},
        "n8n": {"reachable": bool(executions), "recent_executions": len(executions)},
        "moneyprintrturbo": {"reachable": mpt_tasks is not None, "tasks": len(mpt_tasks or []),
                            "recent_failures": _mpt_failure_summary(mpt_tasks)},
        "model_providers": db.scalar(select(func.count()).select_from(ProviderConnection).where(
            ProviderConnection.org_id == user.org_id, ProviderConnection.api_key_ciphertext.isnot(None)
        )) or 0,
        "storage": {"media": _dir_size("/opt/ai-studio/data/media"), "renders": _dir_size("/opt/top5-render/renders")},
    }


def _mpt_tasks() -> list[dict[str, Any]] | None:
    try:
        import urllib.request

        with urllib.request.urlopen("http://127.0.0.1:8099/api/v1/tasks", timeout=10) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
            return (data.get("data") or {}).get("tasks") or []
    except Exception:
        return None


def _mpt_failure_summary(tasks: list[dict[str, Any]] | None) -> list[dict[str, Any]]:
    if not tasks:
        return []
    out = []
    for t in tasks[:10]:
        if t.get("failed_stage"):
            out.append({"task_id": t.get("task_id"), "failed_stage": t.get("failed_stage"), "error": t.get("error")})
    return out


def _dir_size(path: str) -> int:
    total = 0
    root = Path(path)
    if not root.exists():
        return 0
    for p in root.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


from pathlib import Path  # noqa: E402


@router.get("/analytics")
def analytics(project_id: str | None = None, platform: str | None = None, fmt: str | None = None,
              start: str | None = None, end: str | None = None,
              user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Global analytics. Rows are imported snapshots; calculated rows are derived from them."""
    from ..models import AnalyticsSnapshot

    stmt = select(AnalyticsSnapshot)
    if project_id:
        stmt = stmt.where(AnalyticsSnapshot.project_id == uuid.UUID(project_id))
    if platform:
        stmt = stmt.where(AnalyticsSnapshot.platform == platform)
    if fmt:
        stmt = stmt.where(AnalyticsSnapshot.format == fmt)
    if start:
        stmt = stmt.where(AnalyticsSnapshot.metric_date >= datetime.fromisoformat(start).date())
    if end:
        stmt = stmt.where(AnalyticsSnapshot.metric_date <= datetime.fromisoformat(end).date())
    rows = db.execute(stmt.order_by(AnalyticsSnapshot.metric_date.desc()).limit(500)).scalars().all()
    return {"items": [
        {"id": str(r.id), "project_id": str(r.project_id), "content_id": str(r.content_id) if r.content_id else None,
         "platform": r.platform, "metric_date": r.metric_date.isoformat(), "views": r.views, "likes": r.likes,
         "comments": r.comments, "shares": r.shares, "source": r.source, "imported_at": r.imported_at}
        for r in rows
    ], "total": len(rows),
        "note": "Imported snapshots are shown as imported. Calculated metrics are derived from imported rows; missing data is null."}
