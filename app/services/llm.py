"""LLM adapter (OpenAI-compatible chat completions).

Returns a structured result instead of raising so the UI can show a real,
actionable reason when no provider is configured.
"""
from __future__ import annotations

import json
import urllib.error
import uuid
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable

from sqlalchemy.orm import Session

from ..models import ProviderConnection

_OPENCODE_SESSION = f"studio-{uuid.uuid4().hex}"


@dataclass
class LLMResult:
    ok: bool
    text: str | None = None
    error: str | None = None
    model: str | None = None
    usage: dict[str, Any] | None = None


def _decrypt(connection: ProviderConnection) -> str:
    from ..security import decrypt_secret

    return decrypt_secret(connection.api_key_ciphertext)


def complete_openai(
    *,
    base_url: str,
    api_key: str,
    model: str,
    system: str,
    user: str,
    temperature: float = 0.2,
    max_tokens: int = 2000,
) -> LLMResult:
    """Call an OpenAI-compatible /chat/completions endpoint."""
    base_url = base_url.rstrip("/")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {api_key}",
        "User-Agent": "ai-content-studio/1.0",
    }
    from .. import config as settings

    session_id = getattr(settings, "LLM_SESSION_ID", "")
    if not session_id and "opencode.ai" in base_url.lower():
        # OpenCode Go requires a per-session routing header even for API keys.
        session_id = _OPENCODE_SESSION
    if session_id:
        headers["x-opencode-session"] = session_id
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        exc.read()
        return LLMResult(ok=False, error=f"provider_http_{exc.code}", text=None)
    except Exception as exc:
        return LLMResult(ok=False, error=f"provider_unreachable: {exc}")

    try:
        text = data["choices"][0]["message"]["content"]
    except Exception:
        return LLMResult(ok=False, error="unexpected_provider_response")
    return LLMResult(ok=True, text=text, model=model, usage=data.get("usage"))


def complete(
    db: Session,
    *,
    connection_id: str | None,
    model: str | None,
    system: str,
    user: str,
    temperature: float = 0.2,
    max_tokens: int = 2000,
) -> LLMResult:
    connection = db.get(ProviderConnection, connection_id) if connection_id else None
    if connection is None or not connection.api_key_ciphertext:
        return LLMResult(ok=False, error="no_provider_configured")
    model = model or connection.default_model
    if not model:
        return LLMResult(ok=False, error="no_model_selected")
    return complete_openai(
        base_url=connection.base_url or "https://api.openai.com/v1",
        api_key=_decrypt(connection),
        model=model,
        system=system,
        user=user,
        temperature=temperature,
        max_tokens=max_tokens,
    )


def resolve_project_llm(db: Session, project_id: str | None, task: str = "script") -> tuple[ProviderConnection | None, str | None]:
    """Return the configured project connection or the org default connection.

    A project-level AIProjectConfig wins; otherwise a default/first provider
    connection with a stored key is used so adding a provider in Settings is
    enough to make script generation work.
    """
    import uuid as _uuid

    from sqlalchemy import select

    from ..models import AIProjectConfig, Project

    project = None
    if project_id:
        try:
            project = db.get(Project, _uuid.UUID(str(project_id)))
        except ValueError:
            project = None
    cfg = None
    if project is not None:
        cfg = db.scalar(
            select(AIProjectConfig)
            .where(AIProjectConfig.project_id == project.id, AIProjectConfig.task == task)
            .order_by(AIProjectConfig.is_default.desc())
            .limit(1)
        )
    connection = db.get(ProviderConnection, cfg.provider_connection_id) if cfg and cfg.provider_connection_id else None
    if connection is not None and connection.api_key_ciphertext and connection.status != "revoked":
        return connection, (cfg.model or connection.default_model)
    if project is not None:
        connection = db.scalar(
            select(ProviderConnection)
            .where(
                ProviderConnection.org_id == project.org_id,
                ProviderConnection.api_key_ciphertext.isnot(None),
                ProviderConnection.status != "revoked",
            )
            .order_by(ProviderConnection.is_default.desc(), ProviderConnection.created_at.asc())
            .limit(1)
        )
        if connection is not None:
            configured_model = cfg.model if cfg and cfg.provider_connection_id == connection.id else None
            return connection, (configured_model or connection.default_model)
    return None, None


def resolve_template(template: str, variables: dict[str, str]) -> str:
    def _replacer(match: Iterable[str]) -> str:
        key = match[0] if isinstance(match, tuple) else match
        return str(variables.get(key, match))

    import re

    return re.sub(
        r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}",
        lambda m: str(variables.get(m.group(1), m.group(0))),
        template,
    )


def parse_json(text: str | None) -> Any | None:
    if not text:
        return None
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.split("```", 2)[1]
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
    try:
        return json.loads(cleaned)
    except Exception:
        pass
    starts = [index for index in (cleaned.find("{"), cleaned.find("[")) if index >= 0]
    if starts:
        start = min(starts)
        end = max(cleaned.rfind("}"), cleaned.rfind("]"))
        if end > start:
            try:
                return json.loads(cleaned[start:end + 1])
            except Exception:
                return None
    return None
