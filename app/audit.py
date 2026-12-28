from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import Request
from sqlalchemy.orm import Session

from .models import AuditLog, User


def log_audit(
    db: Session,
    *,
    action: str,
    actor: User | None,
    entity_type: str | None = None,
    entity_id: str | None = None,
    project_id: str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    db.add(
        AuditLog(
            org_id=actor.org_id if actor else None,
            actor_id=actor.id if actor else None,
            action=action,
            entity_type=entity_type,
            entity_id=str(entity_id) if entity_id else None,
            project_id=_uuid_or_none(project_id),
            details=details or {},
            ip=(request.client.host if request and request.client else None),
            user_agent=(request.headers.get("user-agent") if request else None)[:256],
        )
    )
    db.flush()


def _uuid_or_none(value: str | None) -> uuid.UUID | None:
    if not value:
        return None
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


def utcnow() -> datetime:
    return datetime.now(timezone.utc)
