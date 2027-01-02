"""Internal n8n pipeline endpoints: LLM script generation and TTS synthesis.

The n8n workflow authenticates with the shared webhook secret (X-Studio-Token).
Provider credentials stay in the Studio database or validated environment; they are
never returned in responses or written to logs.
"""
from __future__ import annotations

import hmac
import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from .. import config as settings
from ..db import get_db
from ..models import Project, StyleShot, StyleTemplate, StyleTemplateVersion
from ..security import decrypt_secret
from ..services import llm, tts

router = APIRouter(prefix="/api/pipeline", tags=["pipeline"])


def _authorize(request: Request) -> None:
    expected = settings.N8N_WEBHOOK_SECRET
    provided = request.headers.get("X-Studio-Token") or ""
    if not expected or not hmac.compare_digest(provided, expected):
        raise HTTPException(status_code=401, detail={"code": "unauthorized"})


class ScriptIn(BaseModel):
    project_id: str
    content_id: str | None = None
    topic: str = Field(min_length=1, max_length=500)
    template_id: str | None = None
    spec: dict[str, Any] = {}


class TTSIn(BaseModel):
    content_id: str
    storyboard: dict[str, Any] | None = None
    script: dict[str, Any] | None = None


class TemplateIn(BaseModel):
    template_id: str | None = None


def _resolve_llm(db: Session, project_id: str) -> dict[str, str] | None:
    connection, model = llm.resolve_project_llm(db, project_id, task="script")
    if connection is not None and connection.api_key_ciphertext and model:
        try:
            api_key = decrypt_secret(connection.api_key_ciphertext)
        except Exception:
            api_key = ""
        base_url = (connection.base_url or "https://api.openai.com/v1").rstrip("/")
        if api_key and base_url and model:
            return {"base_url": base_url, "api_key": api_key, "model": model}
    if settings.LLM_BASE_URL and settings.LLM_API_KEY and settings.LLM_MODEL:
        return {
            "base_url": settings.LLM_BASE_URL,
            "api_key": settings.LLM_API_KEY,
            "model": settings.LLM_MODEL,
        }
    return None


def _normalize_script(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict):
        return None
    scenes = raw.get("scenes")
    if not isinstance(scenes, list) or not scenes:
        return None
    normalized = []
    cursor = 0.0
    for scene in scenes[:100]:
        if not isinstance(scene, dict):
            continue
        try:
            dur = max(1.0, min(float(scene.get("dur") or scene.get("duration") or 5), 300.0))
        except (TypeError, ValueError):
            dur = 5.0
        subtitle = str(scene.get("subtitle") or scene.get("caption") or scene.get("narration") or scene.get("title") or "")[:500]
        narration = str(scene.get("narration") or subtitle or scene.get("title") or "")[:2000]
        if not narration.strip():
            continue
        normalized.append({
            "id": str(scene.get("id") or f"s{len(normalized) + 1}"),
            "start": round(float(scene.get("start") if scene.get("start") is not None else cursor), 3),
            "dur": dur,
            "narration": narration,
            "subtitle": subtitle or narration[:500],
            "title": str(scene.get("title") or subtitle or f"Scene {len(normalized) + 1}")[:200],
            "visual": str(scene.get("visual") or "text_card")[:200],
            "bullets": scene.get("bullets") if isinstance(scene.get("bullets"), list) else [],
        })
        cursor += dur
    if not normalized:
        return None
    return {
        "hook": str(raw.get("hook") or normalized[0]["subtitle"] or "")[:500],
        "scenes": normalized,
        "verdict": str(raw.get("verdict") or "")[:1000],
        "cta": str(raw.get("cta") or "")[:500],
    }


@router.post("/template")
def template_spec(body: TemplateIn, request: Request, db: Session = Depends(get_db)):
    """Return the latest style-template spec/shots for the n8n analyze step."""
    _authorize(request)
    if not body.template_id:
        return {"ok": True, "template_id": None, "spec": {}, "shots": []}
    try:
        template_id = uuid.UUID(body.template_id)
    except ValueError:
        return {"ok": False, "error_code": "invalid_template_id", "message": "template_id must be a UUID"}
    template = db.get(StyleTemplate, template_id)
    if template is None:
        return {"ok": False, "error_code": "template_not_found", "message": "Style template not found"}
    version = db.scalar(
        select(StyleTemplateVersion)
        .where(StyleTemplateVersion.template_id == template.id)
        .order_by(StyleTemplateVersion.created_at.desc())
        .limit(1)
    )
    if version is None:
        return {"ok": False, "error_code": "version_not_found", "message": "Style template has no versions"}
    shots = db.scalars(
        select(StyleShot)
        .where(StyleShot.template_id == template.id, StyleShot.template_version_id == version.id)
        .order_by(StyleShot.index)
    ).all()
    return {
        "ok": True,
        "template_id": str(template.id),
        "template_name": template.name,
        "version": version.version,
        "spec": version.spec or {},
        "shots": [
            {
                "index": shot.index, "label": shot.label, "method": shot.method,
                "settings": shot.settings or {}, "captions": shot.captions or [],
                "prompts": shot.prompts or {},
            }
            for shot in shots
        ],
    }


@router.post("/script")
def generate_script(body: ScriptIn, request: Request, db: Session = Depends(get_db)):
    _authorize(request)
    config = _resolve_llm(db, body.project_id)
    if config is None:
        return {
            "ok": False,
            "error_code": "provider_missing",
            "message": "Configure a script provider connection or set LLM_BASE_URL/LLM_API_KEY/LLM_MODEL.",
        }
    shots = (body.spec.get("shots") if isinstance(body.spec, dict) else None) or []
    system = (
        "You write short-form vertical video scripts. Return strict JSON only with "
        "hook, scenes (id, start, dur, narration, subtitle, title, visual, bullets), verdict, cta. "
        "Never reuse footage, audio, music, logos, or faces from a reference video."
    )
    user = "\n".join([
        f"Topic: {body.topic}",
        f"Template: {body.template_id or settings.DEFAULT_RENDER_TEMPLATE}",
        f"Shots: {llm.parse_json(str(shots)) if shots else []}",
        "Write 4-7 scenes for a 1080x1920 vertical video. Each scene needs subtitle and narration.",
        "Return JSON only.",
    ])
    script = None
    last_error = "provider_failed"
    for _attempt in range(2):
        result = llm.complete_openai(
            base_url=config["base_url"],
            api_key=config["api_key"],
            model=config["model"],
            system=system,
            user=user,
            temperature=0.2 if _attempt == 0 else 0.4,
            max_tokens=4000,
        )
        if not result.ok:
            last_error = result.error or "provider_failed"
            continue
        parsed = llm.parse_json(result.text)
        script = _normalize_script(parsed)
        if script is not None:
            return {
                "ok": True,
                "script": script,
                "model": result.model,
                "content_id": body.content_id,
                "topic": body.topic,
                "template_id": body.template_id,
            }
        last_error = "invalid_script"
    if last_error == "invalid_script":
        return {"ok": False, "error_code": "invalid_script",
                "message": "The model returned no usable script scenes."}
    return {"ok": False, "error_code": last_error,
            "message": "The configured LLM provider did not return a script."}


@router.post("/tts")
def synthesize_tts(body: TTSIn, request: Request):
    _authorize(request)
    try:
        result = tts.synthesize_storyboard(
            content_id=body.content_id,
            storyboard=body.storyboard,
            script=body.script,
        )
    except tts.TTSError as exc:
        return {"ok": False, "error_code": exc.code, "message": exc.message, "audio_path": None}
    return {**result, "content_id": body.content_id}
