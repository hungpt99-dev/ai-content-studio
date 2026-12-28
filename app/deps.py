from __future__ import annotations

from typing import Any, Callable

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from .audit import log_audit
from .db import get_db
from .models import User
from .security import (
    PROJECT_ROLES,
    ROLE_RANK,
    decode_token,
    require_project_role,
)

SESSION_COOKIE = "studio_session"
CSRF_COOKIE = "studio_csrf"
CSRF_HEADER = "x-csrf-token"
SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}


def current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail={"code": "unauthenticated", "message": "Authentication required"})
    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
    except Exception:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail={"code": "session_invalid", "message": "Session expired or invalid"})
    user = db.get(User, user_id) if user_id else None
    if user is None or not user.is_active:
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail={"code": "session_invalid", "message": "Session invalid"})
    return user


def require_csrf(request: Request) -> None:
    if request.method in SAFE_METHODS:
        return
    from fastapi import HTTPException

    sent = request.headers.get(CSRF_HEADER)
    expected = request.cookies.get(CSRF_COOKIE)
    if not sent or not expected or not __import__("secrets").compare_digest(sent, expected):
        raise HTTPException(status_code=403, detail={"code": "csrf_failed", "message": "CSRF validation failed"})


def project_access(min_role: str = "viewer") -> Callable[..., Any]:
    """Dependency factory: reads ?project_id or :project_id path via request."""

    def _dep(
        request: Request,
        user: User = Depends(current_user),
        db: Session = Depends(get_db),
    ) -> tuple[User, Session, object, str | None]:
        from fastapi import HTTPException

        project_id: str | None = request.path_params.get("project_id") or request.query_params.get("project_id")
        if project_id is None:
            raise HTTPException(status_code=400, detail={"code": "project_id_required"})
        try:
            project, membership = require_project_role(db, user, project_id, min_role)
        except LookupError:
            raise HTTPException(status_code=404, detail={"code": "project_not_found"})
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
        return user, db, project, membership

    return _dep


def can(user: User, role: str) -> bool:
    from .security import ROLE_RANK

    return ROLE_RANK.get(user.global_role, 0) >= ROLE_RANK.get(role, 0)


def audit(
    db: Session,
    user: User,
    action: str,
    entity_type: str | None = None,
    entity_id: str | None = None,
    project_id: str | None = None,
    details: dict[str, Any] | None = None,
    request: Request | None = None,
) -> None:
    log_audit(db, action=action, actor=user, entity_type=entity_type, entity_id=entity_id,
              project_id=project_id, details=details, request=request)
