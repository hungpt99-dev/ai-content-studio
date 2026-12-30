"""LLM adapter (OpenAI-compatible chat completions).

Returns a structured result instead of raising so the UI can show a real,
actionable reason when no provider is configured.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Iterable

from sqlalchemy.orm import Session

from ..models import ProviderConnection
def _decrypt(connection: ProviderConnection) -> str:
    from ..security import decrypt_secret

    return decrypt_secret(connection.api_key_ciphertext)


@dataclass
class LLMResult:
    ok: bool
    text: str | None = None
    error: str | None = None
    model: str | None = None
    usage: dict[str, Any] | None = None


def _decrypt(connection: ProviderConnection) -> str:
    from .integrations import decrypt_secret

    return decrypt_secret(connection.api_key_ciphertext)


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
    base_url = (connection.base_url or "https://api.openai.com/v1").rstrip("/")
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ],
        "temperature": temperature,
        "max_tokens": max_tokens,
    }
    req = urllib.request.Request(
        f"{base_url}/chat/completions",
        data=json.dumps(payload).encode("utf-8"),
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_decrypt(connection)}",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:1000]
        return LLMResult(ok=False, error=f"provider_http_{exc.code}", text=None)
    except Exception as exc:
        return LLMResult(ok=False, error=f"provider_unreachable: {exc}")

    try:
        text = data["choices"][0]["message"]["content"]
    except Exception:
        return LLMResult(ok=False, error="unexpected_provider_response")
    return LLMResult(ok=True, text=text, model=model, usage=data.get("usage"))


def resolve_template(template: str, variables: dict[str, str]) -> str:
    def _replacer(match: Iterable[str]) -> str:
        key = match[0] if isinstance(match, tuple) else match
        return str(variables.get(key, match))

    import re

    return re.sub(r"\{\{\s*([a-zA-Z0-9_]+)\s*\}\}", lambda m: str(variables.get(m.group(1), m.group(0))), template)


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
        return None
