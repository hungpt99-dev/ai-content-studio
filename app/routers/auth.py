from __future__ import annotations

import secrets
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import PUBLIC_API_PREFIX
from ..db import get_db
from ..deps import CSRF_COOKIE, SESSION_COOKIE, current_user
from ..models import Project, ProjectMember, User, utcnow
from ..security import create_token, verify_password

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: str
    email: str
    display_name: str
    global_role: str
    is_active: bool

    model_config = {"from_attributes": True}


class MeOut(BaseModel):
    user: UserOut
    projects: list[dict[str, Any]]


def _public_user(user: User) -> dict[str, Any]:
    return {
        "id": str(user.id),
        "email": user.email,
        "display_name": user.display_name,
        "global_role": user.global_role,
        "is_active": user.is_active,
    }


@router.post("/login")
def login(body: LoginIn, request: Request, response: Response, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == str(body.email).lower()))
    if user is None or not verify_password(body.password, user.password_hash) or not user.is_active:
        # Constant-ish response: same shape whether email or password is wrong.
        from fastapi import HTTPException

        raise HTTPException(status_code=401, detail={"code": "invalid_credentials", "message": "Email or password is incorrect"})
    user.last_login_at = utcnow()
    db.commit()
    token = create_token(user)
    csrf = secrets.token_urlsafe(32)
    response.set_cookie(SESSION_COOKIE, token, httponly=True, samesite="lax", secure=False, max_age=60 * 60 * 12)
    response.set_cookie(CSRF_COOKIE, csrf, httponly=False, samesite="lax", secure=False, max_age=60 * 60 * 12)
    return {"user": _public_user(user), "csrf": csrf}


@router.post("/logout")
def logout(request: Request, response: Response):
    response.delete_cookie(SESSION_COOKIE)
    response.delete_cookie(CSRF_COOKIE)
    return {"ok": True}


@router.get("/me", response_model=MeOut)
def me(user: User = Depends(current_user), db: Session = Depends(get_db)):
    memberships = db.execute(
        select(Project, ProjectMember.project_role)
        .join(ProjectMember, ProjectMember.project_id == Project.id)
        .where(ProjectMember.user_id == user.id)
        .order_by(Project.name)
    ).all()
    projects = [
        {
            "id": str(p.id),
            "name": p.name,
            "slug": p.slug,
            "status": p.status,
            "project_role": role,
        }
        for p, role in memberships
    ]
    return {"user": _public_user(user), "projects": projects}
