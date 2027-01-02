from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Any

import jwt
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from sqlalchemy.orm import Session

from .config import ENCRYPTION_KEY, JWT_ALG, JWT_TTL_HOURS, SECRET_KEY
from .models import User, utcnow

ROLE_RANK = {
    "viewer": 0,
    "reviewer": 1,
    "editor": 2,
    "manager": 3,
    "admin": 4,
    "owner": 5,
}

GLOBAL_ROLES = set(ROLE_RANK)
PROJECT_ROLES = {"owner", "manager", "editor", "reviewer", "viewer"}


def hash_password(password: str) -> str:
    if len(password) < 10:
        raise ValueError("Password must be at least 10 characters")
    salt = secrets.token_bytes(16)
    dk = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2 ** 14, r=8, p=1, dklen=32)
    return "scrypt$16384$8$1${}${}".format(
        base64.b64encode(salt).decode(), base64.b64encode(dk).decode()
    )


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt_b64, hash_b64 = stored.split("$")
        if scheme != "scrypt":
            return False
        salt = base64.b64decode(salt_b64)
        expected = base64.b64decode(hash_b64)
        dk = hashlib.scrypt(
            password.encode("utf-8"), salt=salt, n=int(n), r=int(r), p=int(p), dklen=len(expected)
        )
        return hmac.compare_digest(dk, expected)
    except Exception:
        return False


def _cipher() -> AESGCM:
    raw = (ENCRYPTION_KEY or "").strip()
    key = b""
    try:
        key = base64.b64decode(raw, validate=True)
    except Exception:
        key = b""
    if len(key) != 32 and len(raw) == 64:
        # Legacy installer versions generated a 64-char hex key; keep existing
        # installs decrypting without silently rotating their key.
        try:
            candidate = bytes.fromhex(raw)
            if len(candidate) == 32:
                key = candidate
        except ValueError:
            pass
    if len(key) != 32:
        raise RuntimeError("STUDIO_ENCRYPTION_KEY must be 32 bytes base64-encoded (or legacy 64 hex chars)")
    return AESGCM(key)


def encrypt_secret(plaintext: str) -> str:
    nonce = secrets.token_bytes(12)
    ct = _cipher().encrypt(nonce, plaintext.encode("utf-8"), None)
    return base64.b64encode(nonce + ct).decode()


def decrypt_secret(envelope: str) -> str:
    raw = base64.b64decode(envelope)
    return _cipher().decrypt(raw[:12], raw[12:], None).decode("utf-8")


def create_token(user: User) -> str:
    payload = {
        "sub": str(user.id),
        "role": user.global_role,
        "iat": datetime.now(timezone.utc),
        "exp": datetime.now(timezone.utc) + timedelta(hours=JWT_TTL_HOURS),
    }
    return jwt.encode(payload, SECRET_KEY, algorithm=JWT_ALG)


def decode_token(token: str) -> dict[str, Any]:
    return jwt.decode(token, SECRET_KEY, algorithms=[JWT_ALG])


def csrf_token() -> str:
    return secrets.token_urlsafe(32)


def constant_time_eq(a: str, b: str) -> bool:
    return hmac.compare_digest(a or "", b or "")


def project_role_rank(user: User, membership_role: str | None) -> int:
    if user.global_role in ("owner", "admin"):
        return ROLE_RANK["admin"]
    if membership_role is None:
        return -1
    return ROLE_RANK.get(membership_role, -1)


def require_project_role(
    db: Session, user: User, project_id: str, min_role: str = "viewer"
) -> tuple[object, str | None]:
    """Return (project, membership_role) or raise PermissionError/LookupError."""
    from .models import Project, ProjectMember

    project = db.get(Project, project_id) if project_id else None
    if project is None:
        raise LookupError("project_not_found")
    if user.global_role in ("owner", "admin"):
        return project, None
    member = db.query(ProjectMember).filter_by(project_id=project_id, user_id=user.id).first()
    if member is None:
        raise PermissionError("project_access_denied")
    if ROLE_RANK.get(member.project_role, 0) < ROLE_RANK.get(min_role, 0):
        raise PermissionError("insufficient_project_role")
    return project, member.project_role


def assert_project_access(db: Session, user: User, project_id: str | None, min_role: str = "viewer") -> None:
    if project_id is None:
        if user.global_role not in ("owner", "admin", "manager", "editor", "reviewer", "viewer"):
            raise PermissionError("forbidden")
        return
    require_project_role(db, user, project_id, min_role)


def new_csrf_cookie_value() -> str:
    return secrets.token_urlsafe(32)
