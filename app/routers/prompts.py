"""Prompt Studio: per-project prompt libraries, versions, assignments, test playground."""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..deps import audit, current_user
from ..models import (
    AIProjectConfig,
    Prompt,
    PromptVersion,
    Project,
    User,
    Workflow,
    WorkflowVersion,
)
from ..services.llm import complete, parse_json, resolve_template

router = APIRouter(prefix="/api/prompts", tags=["prompts"])

CATEGORIES = [
    "idea-generation", "research", "fact-verification", "script-writing", "storytelling",
    "storyboard", "visual-direction", "asset-discovery", "image-selection", "voice-direction",
    "video-qc", "content-optimization", "publishing-description", "hashtag-generation",
]


class PromptCreate(BaseModel):
    project_id: str | None = None
    category: str
    name: str = Field(min_length=2, max_length=160)
    description: str | None = None
    system_prompt: str
    user_template: str
    output_format: str = "text"
    model_connection_id: str | None = None
    model: str | None = None
    temperature: float = 0.2
    top_p: float = 1.0
    max_tokens: int = 2000
    variables: list[str] = []


class PromptUpdate(BaseModel):
    name: str | None = None
    description: str | None = None
    system_prompt: str | None = None
    user_template: str | None = None
    output_format: str | None = None
    model_connection_id: str | None = None
    model: str | None = None
    temperature: float | None = None
    top_p: float | None = None
    max_tokens: int | None = None
    changelog: str | None = None
    confirm: bool = False


class TestIn(BaseModel):
    sample_input: str = ""
    variables: dict[str, str] = {}
    model_connection_id: str | None = None
    model: str | None = None
    version: int | None = None


def _get_prompt(db: Session, prompt_id: str, user: User) -> Prompt:
    prompt = db.get(Prompt, uuid.UUID(prompt_id))
    if prompt is None:
        raise HTTPException(status_code=404, detail={"code": "prompt_not_found"})
    if prompt.project_id is not None:
        from ..deps import require_project_role

        try:
            require_project_role(db, user, str(prompt.project_id), "viewer")
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    elif user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    return prompt


def _version(db: Session, prompt: Prompt, version: int | None = None) -> PromptVersion:
    target = version or prompt.current_version
    row = db.scalar(select(PromptVersion).where(PromptVersion.prompt_id == prompt.id, PromptVersion.version == target))
    if row is None:
        raise HTTPException(status_code=404, detail={"code": "prompt_version_not_found"})
    return row


def _prompt_out(db: Session, prompt: Prompt, version: PromptVersion | None = None) -> dict[str, Any]:
    v = version or _version(db, prompt)
    return {
        "id": str(prompt.id), "project_id": str(prompt.project_id) if prompt.project_id else None,
        "category": prompt.category, "name": prompt.name, "description": prompt.description,
        "output_format": prompt.output_format, "model": prompt.model, "temperature": prompt.temperature,
        "top_p": prompt.top_p, "max_tokens": prompt.max_tokens, "status": prompt.status,
        "current_version": prompt.current_version,
        "system_prompt": v.system_prompt, "user_template": v.user_template, "variables": v.variables or [],
        "changelog": v.changelog, "created_at": prompt.created_at,
    }


@router.get("")
def list_prompts(
    project_id: str | None = Query(None), category: str | None = Query(None),
    q: str | None = Query(None), include_global: bool = True,
    user: User = Depends(current_user), db: Session = Depends(get_db),
):
    from ..deps import require_project_role

    stmt = select(Prompt)
    if project_id:
        try:
            project, _ = require_project_role(db, user, project_id, "viewer")
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
        stmt = stmt.where((Prompt.project_id == project.id) | (Prompt.project_id.is_(None) if include_global else False))
    elif user.global_role not in ("owner", "admin", "manager"):
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    if category:
        stmt = stmt.where(Prompt.category == category)
    if q:
        stmt = stmt.where(Prompt.name.ilike(f"%{q}%") | Prompt.description.ilike(f"%{q}%"))
    rows = db.scalars(stmt.order_by(Prompt.category, Prompt.name)).all()
    return {"items": [_prompt_out(db, p) for p in rows]}


@router.post("", status_code=201)
def create_prompt(body: PromptCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    project = None
    if body.project_id:
        from ..deps import require_project_role

        try:
            project, _ = require_project_role(db, user, body.project_id, "editor")
        except PermissionError:
            raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    if body.category not in CATEGORIES:
        raise HTTPException(status_code=400, detail={"code": "invalid_category", "allowed": CATEGORIES})
    prompt = Prompt(
        org_id=user.org_id, project_id=project.id if project else None, category=body.category, name=body.name,
        description=body.description, system_prompt=body.system_prompt, user_template=body.user_template,
        output_format=body.output_format, model_connection_id=uuid.UUID(body.model_connection_id) if body.model_connection_id else None,
        model=body.model, temperature=body.temperature, top_p=body.top_p, max_tokens=body.max_tokens,
        status="active", current_version=1, created_by=user.id,
    )
    db.add(prompt)
    db.flush()
    db.add(PromptVersion(
        prompt_id=prompt.id, version=1, system_prompt=body.system_prompt, user_template=body.user_template,
        variables=body.variables, model=body.model, temperature=body.temperature, output_format=body.output_format,
        changelog="Initial version", created_by=user.id,
    ))
    audit(db, user, "prompt.create", "prompt", str(prompt.id), str(project.id) if project else None,
          {"name": prompt.name, "category": prompt.category}, request)
    db.commit()
    return {"id": str(prompt.id), "current_version": 1}


@router.get("/{prompt_id}")
def get_prompt(prompt_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prompt = _get_prompt(db, prompt_id, user)
    versions = db.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt.id)
                         .order_by(PromptVersion.version.desc())).all()
    return {
        "prompt": _prompt_out(db, prompt),
        "versions": [{"version": v.version, "changelog": v.changelog, "created_at": v.created_at,
                      "model": v.model, "temperature": v.temperature, "variables": v.variables} for v in versions],
    }


@router.patch("/{prompt_id}")
def update_prompt(prompt_id: str, body: PromptUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prompt = _get_prompt(db, prompt_id, user, "editor")
    version = _version(db, prompt)
    changes = body.model_dump(exclude_unset=True, exclude={"changelog", "confirm"})
    if prompt.current_version > 1 and not body.confirm:
        # Production prompt in active use: require explicit confirmation.
        in_use = db.scalar(
            select(WorkflowVersion).join(Workflow, Workflow.id == WorkflowVersion.workflow_id)
            .where(Workflow.status == "active")
        )
        if in_use:
            raise HTTPException(status_code=409, detail={
                "code": "production_prompt_confirmation_required",
                "message": "This prompt is used by an active workflow. Confirm that the new version may replace it.",
            })
    new_version = prompt.current_version + 1
    updated = dict(version.__dict__)
    for key, value in changes.items():
        if key in {"system_prompt", "user_template", "model", "temperature", "top_p", "max_tokens", "output_format"}:
            setattr(prompt, key, value)
    db.add(PromptVersion(
        prompt_id=prompt.id, version=new_version,
        system_prompt=prompt.system_prompt, user_template=prompt.user_template,
        variables=version.variables or [], model=prompt.model, temperature=prompt.temperature,
        output_format=prompt.output_format, changelog=body.changelog or "Updated prompt", created_by=user.id,
    ))
    prompt.current_version = new_version
    audit(db, user, "prompt.update", "prompt", prompt.id, str(prompt.project_id) if prompt.project_id else None,
          {"version": new_version, "changes": list(changes.keys())}, request)
    db.commit()
    return {"ok": True, "version": new_version}


@router.post("/{prompt_id}/duplicate", status_code=201)
def duplicate_prompt(prompt_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    source = _get_prompt(db, prompt_id, user, "editor")
    clone = Prompt(
        org_id=source.org_id, project_id=source.project_id, category=source.category,
        name=f"{source.name} (copy)", description=source.description, system_prompt=source.system_prompt,
        user_template=source.user_template, output_format=source.output_format,
        model_connection_id=source.model_connection_id, model=source.model, temperature=source.temperature,
        top_p=source.top_p, max_tokens=source.max_tokens, status="active", current_version=1, created_by=user.id,
    )
    db.add(clone)
    db.flush()
    db.add(PromptVersion(prompt_id=clone.id, version=1, system_prompt=source.system_prompt,
                        user_template=source.user_template, variables=[], model=source.model,
                        temperature=source.temperature, output_format=source.output_format,
                        changelog="Copied prompt", created_by=user.id))
    audit(db, user, "prompt.duplicate", "prompt", clone.id, str(clone.project_id) if clone.project_id else None,
          {"source": str(source.id)}, request)
    db.commit()
    return {"id": str(clone.id)}


@router.post("/{prompt_id}/archive")
def archive_prompt(prompt_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prompt = _get_prompt(db, prompt_id, user, "editor")
    prompt.status = "archived"
    audit(db, user, "prompt.archive", "prompt", prompt.id, str(prompt.project_id) if prompt.project_id else None, {}, request)
    db.commit()
    return {"ok": True, "status": prompt.status}


@router.get("/{prompt_id}/versions")
def prompt_versions(prompt_id: str, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prompt = _get_prompt(db, prompt_id, user)
    rows = db.scalars(select(PromptVersion).where(PromptVersion.prompt_id == prompt.id)
                     .order_by(PromptVersion.version.desc())).all()
    return {"items": [{"version": v.version, "changelog": v.changelog, "created_at": v.created_at,
                      "model": v.model, "temperature": v.temperature, "output_format": v.output_format,
                      "variables": v.variables, "system_prompt": v.system_prompt, "user_template": v.user_template}
                     for v in rows]}


@router.post("/{prompt_id}/versions/{version}/restore", status_code=201)
def restore_prompt_version(prompt_id: str, version: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prompt = _get_prompt(db, prompt_id, user, "editor")
    target = _version(db, prompt, version)
    new_version = prompt.current_version + 1
    db.add(PromptVersion(
        prompt_id=prompt.id, version=new_version, system_prompt=target.system_prompt,
        user_template=target.user_template, variables=target.variables or [], model=target.model,
        temperature=target.temperature, output_format=target.output_format,
        changelog=f"Restored version {version}", created_by=user.id,
    ))
    prompt.current_version = new_version
    audit(db, user, "prompt.restore", "prompt", prompt.id, str(prompt.project_id) if prompt.project_id else None,
          {"restored_version": version, "new_version": new_version}, request)
    db.commit()
    return {"ok": True, "version": new_version}


@router.post("/{prompt_id}/test")
def test_prompt(prompt_id: str, body: TestIn, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    prompt = _get_prompt(db, prompt_id, user, "editor")
    version = _version(db, prompt, body.version)
    variables = {
        "project_name": "", "topic": body.sample_input, "target_audience": "", "content_format": "",
        "brand_voice": "", "research_context": "", "video_duration": "",
        **body.variables,
    }
    resolved = resolve_template(version.user_template, variables)
    connection_id = body.model_connection_id or (str(prompt.model_connection_id) if prompt.model_connection_id else None)
    config = db.scalar(select(AIProjectConfig).where(AIProjectConfig.project_id == prompt.project_id)
                       .order_by(AIProjectConfig.is_default.desc()).limit(1)) if prompt.project_id else None
    if connection_id is None and config is not None:
        connection_id = str(config.provider_connection_id) if config.provider_connection_id else None
    model = body.model or prompt.model or (config.model if config else None)
    if connection_id is None:
        return {
            "ok": False, "output": None, "error": "no_provider_configured",
            "message": "No model connection is selected. Add a provider connection in System Settings or choose one for this prompt.",
            "resolved_input": resolved, "prompt_version": version.version,
        }
    result = complete(
        db, connection_id=connection_id, model=model, system=version.system_prompt, user=resolved,
        temperature=version.temperature, max_tokens=version.max_tokens or prompt.max_tokens,
    )
    if not result.ok:
        return {"ok": False, "output": None, "error": result.error,
                "message": "The model provider could not complete this test.",
                "resolved_input": resolved, "prompt_version": version.version}
    return {"ok": True, "output": result.text, "model": result.model,
            "resolved_input": resolved, "prompt_version": version.version}


@router.post("/{prompt_id}/assign-stage")
def assign_stage(prompt_id: str, body: dict[str, Any], request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Assign a prompt to a workflow stage (logical configuration, not an n8n edit)."""
    prompt = _get_prompt(db, prompt_id, user, "editor")
    workflow_id = body.get("workflow_id")
    stage_key = body.get("stage_key")
    if not workflow_id or not stage_key:
        raise HTTPException(status_code=400, detail={"code": "workflow_id_and_stage_required"})
    workflow = db.get(Workflow, uuid.UUID(workflow_id))
    if workflow is None:
        raise HTTPException(status_code=404, detail={"code": "workflow_not_found"})
    from ..deps import require_project_role

    try:
        require_project_role(db, user, str(workflow.project_id), "manager")
    except PermissionError:
        raise HTTPException(status_code=403, detail={"code": "project_access_denied"})
    version = _version(db, prompt) if False else db.scalar(
        select(PromptVersion).where(PromptVersion.prompt_id == prompt.id, PromptVersion.version == prompt.current_version)
    )
    new_version = workflow.current_version + 1
    wf_version = db.scalar(
        select(WorkflowVersion).where(WorkflowVersion.workflow_id == workflow.id, WorkflowVersion.version == workflow.current_version)
    )
    stages = [dict(s) for s in (wf_version.stages if wf_version else [])]
    for stage in stages:
        if stage.get("key") == stage_key:
            stage["prompt_id"] = str(prompt.id)
            stage["prompt_version"] = prompt.current_version
    db.add(WorkflowVersion(workflow_id=workflow.id, version=new_version, stages=stages,
                          settings=dict(wf_version.settings if wf_version else {}),
                          changelog=f"Assigned prompt '{prompt.name}' to {stage_key}", created_by=user.id))
    workflow.current_version = new_version
    audit(db, user, "prompt.assign_stage", "prompt", prompt.id, str(workflow.project_id),
          {"workflow_id": workflow_id, "stage_key": stage_key}, request)
    db.commit()
    return {"ok": True, "workflow_version": new_version}
