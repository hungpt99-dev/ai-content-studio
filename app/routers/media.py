"""Media library (project-aware + shared global assets) and template library."""
from __future__ import annotations

import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from ..config import DATA_DIR
from ..db import get_db
from ..deps import audit, current_user
from ..models import (
    AssetLicense,
    MediaAsset,
    Project,
    Template,
    User,
)
from ..services.integrations import probe_media, store_bytes

router = APIRouter(prefix="/api", tags=["media"])

KINDS = ["product_image", "video", "background", "music", "sfx", "logo", "font", "other"]
TEMPLATE_KINDS = ["video", "intro", "outro", "ranking", "tier_list", "countdown", "versus", "showcase", "subtitle", "background"]


def _visible_project_ids(db: Session, user: User) -> list[uuid.UUID] | None:
    if user.global_role in ("owner", "admin"):
        return None
    from ..models import ProjectMember

    return list(db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all())


def _get_asset(db: Session, asset_id: str, user: User, min_role: str = "viewer") -> MediaAsset:
    asset = db.get(MediaAsset, uuid.UUID(asset_id))
    if asset is None:
        raise HTTPException(status_code=404, detail={"code": "asset_not_found"})
    if asset.project_id is not None:
        from ..deps import require_project_role

        try:
            require_project_role(db, user, str(asset.project_id), min_role)
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    elif min_role != "viewer" and user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return asset


@router.get("/media")
def list_media(
    project_id: str | None = Query(None), kind: str | None = Query(None),
    verification: str | None = Query(None), q: str | None = Query(None),
    shared_only: bool = False, page: int = Query(1, ge=1), page_size: int = Query(24, ge=1, le=100),
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    scope = _visible_project_ids(db, user)
    stmt = select(MediaAsset)
    if project_id:
        stmt = stmt.where(MediaAsset.project_id == uuid.UUID(project_id))
    if scope is not None:
        stmt = stmt.where(or_(MediaAsset.project_id.is_(None), MediaAsset.project_id.in_(scope)))
    if shared_only:
        stmt = stmt.where(MediaAsset.project_id.is_(None))
    if kind:
        stmt = stmt.where(MediaAsset.kind == kind)
    if verification:
        stmt = stmt.where(MediaAsset.verification_status == verification)
    if q:
        stmt = stmt.where(MediaAsset.file_name.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(MediaAsset).where(
        MediaAsset.project_id.in_(scope) if scope is not None else True
    ))
    rows = db.execute(stmt.order_by(MediaAsset.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).scalars().all()
    return {"items": [_asset_out(a) for a in rows], "total": total or 0, "page": page, "page_size": page_size}


def _asset_out(a: MediaAsset) -> dict[str, Any]:
    return {
        "id": str(a.id), "project_id": str(a.project_id) if a.project_id else None, "org_id": str(a.org_id),
        "kind": a.kind, "file_name": a.file_name, "mime_type": a.mime_type, "size_bytes": a.size_bytes,
        "width": a.width, "height": a.height, "duration_seconds": a.duration_seconds,
        "source_url": a.source_url, "creator": a.creator, "license": a.license,
        "verification_status": a.verification_status, "sha256": a.sha256,
        "usage_count": a.usage_count, "created_at": a.created_at, "archived_at": a.archived_at,
    }


@router.post("/media/upload", status_code=201)
async def upload_media(
    request: Request, file: UploadFile = File(...), project_id: str | None = Form(None),
    kind: str = Form("other"), license: str | None = Form(None), source_url: str | None = Form(None),
    creator: str | None = Form(None), user: User = Depends(current_user), db: Session = Depends(get_db),
):
    if kind not in KINDS:
        raise HTTPException(status_code=400, detail={"code": "invalid_kind", "allowed": KINDS})
    data = await file.read()
    if not data:
        raise HTTPException(status_code=400, detail={"code": "empty_file"})
    if len(data) > 200 * 1024 * 1024:
        raise HTTPException(status_code=413, detail={"code": "file_too_large"})
    project = None
    if project_id:
        project = _project_for_upload(db, user, project_id)
    path, sha = store_bytes(data, file.filename or "asset.bin", DATA_DIR / "media")
    meta = probe_media(path)
    duplicate = db.scalar(select(MediaAsset).where(MediaAsset.sha256 == sha, MediaAsset.archived_at.is_(None)))
    asset = MediaAsset(
        org_id=user.org_id, project_id=project.id if project else None, kind=kind,
        file_name=file.filename or "asset.bin", mime_type=file.content_type, size_bytes=len(data),
        width=meta.get("width"), height=meta.get("height"), duration_seconds=meta.get("duration_seconds"),
        storage_path=path, source_url=source_url, creator=creator, license=license,
        verification_status="verified" if license else "unverified", sha256=sha, created_by=user.id,
    )
    db.add(asset)
    db.flush()
    if license:
        db.add(AssetLicense(asset_id=asset.id, license_type=license, commercial_use=True,
                           attribution_required="attribution" in (license or "").lower()))
    audit(db, user, "media.upload", "media_asset", asset.id, str(project.id) if project else None,
          {"file_name": asset.file_name, "sha256": sha, "duplicate": bool(duplicate)}, request)
    db.commit()
    return {"asset": _asset_out(asset), "duplicate_of": str(duplicate.id) if duplicate else None}


def _project_for_upload(db: Session, user: User, project_id: str) -> Project:
    from ..deps import require_project_role

    try:
        project, _ = require_project_role(db, user, project_id, "editor")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return db.get(Project, uuid.UUID(project_id))


@router.get("/media/{asset_id}")
def get_media(asset_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    asset = _get_asset(db, asset_id, user)
    licenses = db.scalars(select(AssetLicense).where(AssetLicense.asset_id == asset.id)).all()
    return {"asset": _asset_out(asset),
            "licenses": [{"license_type": l.license_type, "commercial_use": l.commercial_use,
                          "attribution_required": l.attribution_required, "verified_by": l.verified_by,
                          "verified_at": l.verified_at, "notes": l.notes} for l in licenses]}


class LicenseIn(BaseModel):
    license_type: str
    license_url: str | None = None
    commercial_use: bool = False
    attribution_required: bool = False
    verified_by: str | None = None
    notes: str | None = None


@router.post("/media/{asset_id}/license")
def set_license(asset_id: str, body: LicenseIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    asset = _get_asset(db, asset_id, user, "manager")
    existing = db.scalar(select(AssetLicense).where(AssetLicense.asset_id == asset.id).limit(1))
    if existing:
        existing.license_type = body.license_type
        existing.license_url = body.license_url
        existing.commercial_use = body.commercial_use
        existing.attribution_required = body.attribution_required
        existing.verified_by = body.verified_by
        existing.notes = body.notes
        existing.verified_at = datetime.now(timezone.utc)
    else:
        db.add(AssetLicense(**body.model_dump(), asset_id=asset.id, verified_at=datetime.now(timezone.utc)))
    asset.license = body.license_type
    asset.verification_status = "verified"
    audit(db, user, "media.license_update", "media_asset", asset.id, str(asset.project_id) if asset.project_id else None,
          {"license_type": body.license_type}, request)
    db.commit()
    return {"ok": True}


class ReplaceIn(BaseModel):
    file: UploadFile = File(...)


@router.post("/media/{asset_id}/replace")
async def replace_media(asset_id: str, request: Request, file: UploadFile = File(...),
                       user: User = Depends(current_user), db: Session = Depends(get_db)):
    asset = _get_asset(db, asset_id, user, "editor")
    data = await file.read()
    path, sha = store_bytes(data, file.filename or asset.file_name, DATA_DIR / "media")
    asset.storage_path = path
    asset.file_name = file.filename or asset.file_name
    asset.sha256 = sha
    asset.size_bytes = len(data)
    meta = probe_media(path)
    asset.width = meta.get("width")
    asset.height = meta.get("height")
    asset.duration_seconds = meta.get("duration_seconds")
    asset.verification_status = "unverified"
    audit(db, user, "media.replace", "media_asset", asset.id, str(asset.project_id) if asset.project_id else None,
          {"sha256": sha}, request)
    db.commit()
    return {"asset": _asset_out(asset)}


@router.post("/media/{asset_id}/assign")
def assign_asset(asset_id: str, body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    asset = _get_asset(db, asset_id, user, "manager")
    project = _project_for_upload(db, user, body["project_id"])
    asset.project_id = project.id
    audit(db, user, "media.assign", "media_asset", asset.id, str(project.id), {}, request)
    db.commit()
    return {"ok": True}


@router.post("/media/{asset_id}/archive")
def archive_media(asset_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    asset = _get_asset(db, asset_id, user, "editor")
    asset.archived_at = datetime.now(timezone.utc)
    audit(db, user, "media.archive", "media_asset", asset.id, str(asset.project_id) if asset.project_id else None, {}, request)
    db.commit()
    return {"ok": True}


# ---------------- Templates ----------------


@router.get("/templates")
def list_templates(project_id: str | None = Query(None), kind: str | None = Query(None),
                   user: User = Depends(current_user), db: Session = Depends(get_db)):
    from ..models import ProjectMember

    scope = _visible_project_ids(db, user)
    stmt = select(Template)
    if project_id:
        stmt = stmt.where((Template.project_id == uuid.UUID(project_id)) | (Template.project_id.is_(None)))
    elif scope is not None:
        stmt = stmt.where((Template.project_id.in_(scope)) | (Template.project_id.is_(None)))
    if kind:
        stmt = stmt.where(Template.kind == kind)
    stmt = stmt.where(Template.status == "active")
    rows = db.scalars(stmt.order_by(Template.name)).all()
    return {"items": [_template_out(t) for t in rows]}


def _template_out(t: Template) -> dict[str, Any]:
    return {"id": str(t.id), "org_id": str(t.org_id), "project_id": str(t.project_id) if t.project_id else None,
            "name": t.name, "kind": t.kind, "description": t.description, "version": t.version,
            "supported_formats": t.supported_formats or [], "input_schema": t.input_schema or {},
            "status": t.status, "preview_url": t.preview_url, "created_at": t.created_at}


@router.post("/templates", status_code=201)
def create_template(body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    kind = body.get("kind", "video")
    if kind not in TEMPLATE_KINDS:
        raise HTTPException(status_code=400, detail={"code": "invalid_kind", "allowed": TEMPLATE_KINDS})
    project_id = body.get("project_id")
    project = None
    if project_id:
        from ..deps import require_project_role

        try:
            project, _ = require_project_role(db, user, project_id, "manager")
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    template = Template(
        org_id=user.org_id, project_id=project.id if project else None, name=body["name"], kind=kind,
        description=body.get("description"), version=body.get("version", "1.0.0"),
        supported_formats=body.get("supported_formats", ["9:16"]), input_schema=body.get("input_schema", {}),
        status=body.get("status", "active"), preview_url=body.get("preview_url"),
    )
    db.add(template)
    audit(db, user, "template.create", "template", template.id, str(project.id) if project else None,
          {"name": template.name, "kind": kind}, request)
    db.commit()
    return {"id": str(template.id)}


@router.post("/templates/{template_id}/status")
def change_template_status(template_id: str, body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    template = db.get(Template, uuid.UUID(template_id))
    if template is None:
        raise HTTPException(status_code=404, detail={"code": "template_not_found"})
    if user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "insufficient_role"})
    template.status = body.get("status", "retired")
    audit(db, user, "template.status_update", "template", template.id, str(template.project_id) if template.project_id else None,
          {"status": template.status}, request)
    db.commit()
    return {"ok": True, "status": template.status}
