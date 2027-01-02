from __future__ import annotations

import base64
import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("STUDIO_DATA_DIR", "/opt/ai-studio/data"))

DATABASE_URL = os.environ.get(
    "DATABASE_URL",
    "postgresql+psycopg://n8n:@127.0.0.1:5432/n8n_content?options=-csearch_path%3Dstudio",
)

SECRET_KEY = os.environ.get("STUDIO_SECRET_KEY", "")
ENCRYPTION_KEY = os.environ.get("STUDIO_ENCRYPTION_KEY", "")

JWT_ALG = "HS256"
JWT_TTL_HOURS = int(os.environ.get("STUDIO_JWT_HOURS", "12"))

RENDERER_URL = os.environ.get("RENDERER_URL", "http://renderer:8080")
RENDERER_TOKEN_FILE = os.environ.get("RENDERER_TOKEN_FILE", "/etc/top5-render/token")
RENDERS_DIR = Path(os.environ.get("RENDERS_DIR", "/opt/top5-render/renders"))

# Base URL n8n uses to reach signed Studio callbacks (bundled compose uses the
# service name; external deployments override it with a URL n8n can reach).
STUDIO_CALLBACK_BASE_URL = os.environ.get("STUDIO_CALLBACK_BASE_URL", "http://studio-api:8000")

N8N_BASE_URL = os.environ.get("N8N_BASE_URL", "http://n8n:5678")
N8N_RENDER_WEBHOOK = os.environ.get("N8N_RENDER_WEBHOOK", "/webhook/pipeline-run")
N8N_RUN_WEBHOOK = os.environ.get("N8N_RUN_WEBHOOK", "/webhook/pipeline-run")
N8N_WEBHOOK_SECRET = os.environ.get("N8N_WEBHOOK_SECRET", "")
N8N_CALLBACK_SECRET = os.environ.get("N8N_CALLBACK_SECRET", "")
N8N_API_KEY = os.environ.get("N8N_API_KEY", "")

# Optional env fallback for script generation when a project has no AI config.
LLM_BASE_URL = (os.environ.get("LLM_BASE_URL") or "").strip().rstrip("/")
LLM_API_KEY = os.environ.get("LLM_API_KEY", "")
LLM_MODEL = os.environ.get("LLM_MODEL", "").strip()
LLM_SESSION_ID = os.environ.get("LLM_SESSION_ID", "").strip()

# TTS adapter: espeak | piper | openai | elevenlabs | none
TTS_PROVIDER = (os.environ.get("TTS_PROVIDER") or "espeak").strip().lower()
TTS_VOICE = (os.environ.get("TTS_VOICE") or "en-us").strip() or "en-us"
TTS_SPEED = int(os.environ.get("TTS_SPEED", "165"))
TTS_PIPER_MODEL = os.environ.get("TTS_PIPER_MODEL", "").strip()
TTS_BASE_URL = (os.environ.get("TTS_BASE_URL") or "").strip().rstrip("/")
TTS_API_KEY = os.environ.get("TTS_API_KEY", "")
TTS_MODEL = os.environ.get("TTS_MODEL", "").strip()
DEFAULT_RENDER_TEMPLATE = os.environ.get("STUDIO_DEFAULT_RENDER_TEMPLATE", "hyperframes/top5").strip()

PUBLIC_API_PREFIX = "/api"
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", str(BASE_DIR / "frontend" / "dist")))

def _valid_encryption_key(value: str) -> bool:
    raw = (value or "").strip()
    try:
        if len(base64.b64decode(raw, validate=True)) == 32:
            return True
    except Exception:
        pass
    if len(raw) == 64:
        try:
            return len(bytes.fromhex(raw)) == 32
        except ValueError:
            return False
    return False


for _key, _val in (("STUDIO_SECRET_KEY", SECRET_KEY), ("STUDIO_ENCRYPTION_KEY", ENCRYPTION_KEY)):
    if not _val:
        raise RuntimeError(f"Missing required environment variable: {_key}")
if len(SECRET_KEY) < 32:
    raise RuntimeError("STUDIO_SECRET_KEY must be at least 32 characters")
if not _valid_encryption_key(ENCRYPTION_KEY):
    raise RuntimeError("STUDIO_ENCRYPTION_KEY must be 32 bytes base64-encoded (or legacy 64 hex chars)")
