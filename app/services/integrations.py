"""Adapters for the renderer, n8n and media storage.

Credentials are read server-side. Nothing in this module returns secrets.
"""
from __future__ import annotations

import hashlib
import json
import os
import sqlite3
import subprocess
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..config import N8N_BASE_URL, N8N_RENDER_WEBHOOK, RENDERS_DIR, RENDERER_TOKEN_FILE, RENDERER_URL


class IntegrationError(Exception):
    def __init__(self, message: str, detail: str | None = None, status: int = 502):
        super().__init__(message)
        self.detail = detail
        self.status = status


@dataclass
class RenderResult:
    output_path: str
    render_hash: str
    qc_pass: bool
    qc_failures: int | None
    duration_seconds: float | None
    width: int | None
    height: int | None
    raw: dict[str, Any]


def _renderer_token() -> str:
    try:
        return Path(RENDERER_TOKEN_FILE).read_text(encoding="utf-8").strip()
    except OSError as exc:
        raise IntegrationError("renderer_token_unavailable", str(exc)) from exc


def probe_media(path: str) -> dict[str, Any]:
    """ffprobe-based inspection. Returns empty metadata when ffprobe is absent."""
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration,size:stream=width,height,codec_name,duration",
                "-of", "json", path,
            ],
            capture_output=True, text=True, timeout=20,
        )
        if proc.returncode != 0:
            return {}
        data = json.loads(proc.stdout or "{}")
        streams = data.get("streams") or []
        video = next((s for s in streams if s.get("codec_type") == "video"), {})
        audio = next((s for s in streams if s.get("codec_type") == "audio"), {})
        return {
            "duration_seconds": float(data.get("format", {}).get("duration") or audio.get("duration") or 0) or None,
            "size_bytes": int(data.get("format", {}).get("size") or 0) or None,
            "width": int(video.get("width")) if video.get("width") else None,
            "height": int(video.get("height")) if video.get("height") else None,
            "video_codec": video.get("codec_name"),
            "audio_codec": audio.get("codec_name"),
        }
    except Exception:
        return {}


def render_video(content_id: str, idempotency_key: str | None = None, scope: str = "full", operations: dict | None = None) -> RenderResult:
    """Submit a render to the existing renderer service (Bearer token, tailnet only)."""
    payload = json.dumps({"content_id": content_id, "scope": scope, "operations": operations or {}}).encode("utf-8")
    req = urllib.request.Request(
        f"{RENDERER_URL}/render",
        data=payload,
        method="POST",
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {_renderer_token()}",
            "Idempotency-Key": idempotency_key or content_id,
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=920) as resp:
            body = json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", "replace")[:2000]
        raise IntegrationError("render_failed", detail, status=exc.code) from exc
    except Exception as exc:
        raise IntegrationError("renderer_unreachable", str(exc)) from exc

    if not body.get("file"):
        raise IntegrationError("render_failed", json.dumps(body)[:2000])
    meta = probe_media(body["file"])
    return RenderResult(
        output_path=body["file"],
        render_hash=body.get("render_hash") or _sha256_file(body["file"]),
        qc_pass=bool(body.get("qc_pass")),
        qc_failures=body.get("qc_failures"),
        duration_seconds=meta.get("duration_seconds"),
        width=meta.get("width"),
        height=meta.get("height"),
        raw=body,
    )


def _sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        while True:
            block = fh.read(chunk)
            if not block:
                break
            h.update(block)
    return h.hexdigest()


def n8n_trigger_render(content_id: str, scope: str = "full", operations: dict | None = None) -> dict[str, Any]:
    """Invoke the registered n8n pipeline orchestrator for the render stage."""
    payload = json.dumps({"content_id": content_id, "scope": scope, "operations": operations or {}}).encode("utf-8")
    req = urllib.request.Request(
        f"{N8N_BASE_URL}{N8N_RENDER_WEBHOOK}",
        data=payload,
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=920) as resp:
            return json.loads(resp.read().decode("utf-8") or "{}")
    except urllib.error.HTTPError as exc:
        raise IntegrationError("n8n_render_failed", exc.read().decode("utf-8", "replace")[:2000], exc.code) from exc
    except Exception as exc:
        raise IntegrationError("n8n_unreachable", str(exc)) from exc


def n8n_recent_executions(limit: int = 25) -> list[dict[str, Any]]:
    """Read-only view of n8n executions for monitoring (no writes to n8n)."""
    db_path = os.environ.get("N8N_SQLITE", "/var/lib/n8n/database.sqlite")
    try:
        if not Path(db_path).exists():
            return []
        con = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True, timeout=5)
        con.row_factory = sqlite3.Row
        rows = con.execute(
            """SELECT e.id, e.workflowId, e.status, e.startedAt, e.stoppedAt,
                      w.name AS workflow_name
               FROM execution_entity e
               LEFT JOIN workflow_entity w ON w.id = e.workflowId
               ORDER BY e.startedAt DESC LIMIT ?""",
            (int(limit),),
        ).fetchall()
        con.close()
        return [dict(r) for r in rows]
    except Exception:
        return []


def wait_for_render_dir(content_id: str, timeout_seconds: int = 15) -> str | None:
    """Find the render build directory produced for a content id."""
    if not RENDERS_DIR.exists():
        return None
    prefix = f"{content_id}-"
    best: tuple[float, str] | None = None
    for entry in RENDERS_DIR.iterdir():
        if not entry.is_dir() or not entry.name.startswith(prefix):
            continue
        result = entry / "result.json"
        if not result.exists():
            continue
        mtime = result.stat().st_mtime
        if best is None or mtime > best[0]:
            best = (mtime, str(entry))
    return best[1] if best else None


def file_sha256(path: str) -> str:
    return _sha256_file(path)


def store_bytes(data: bytes, filename: str, media_root: Path) -> tuple[str, str]:
    media_root.mkdir(parents=True, exist_ok=True)
    ext = Path(filename).suffix.lower()[:16] or ".bin"
    stored_name = f"{int(time.time())}-{os.urandom(6).hex()}{ext}"
    path = media_root / stored_name
    path.write_bytes(data)
    return str(path), hashlib.sha256(data).hexdigest()


def utc_timestamp() -> float:
    return time.time()
