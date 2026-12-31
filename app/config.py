from __future__ import annotations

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

RENDERER_URL = os.environ.get("RENDERER_URL", "http://100.97.201.97:8788")
RENDERER_TOKEN_FILE = os.environ.get("RENDERER_TOKEN_FILE", "/etc/top5-render/token")
RENDERS_DIR = Path(os.environ.get("RENDERS_DIR", "/opt/top5-render/renders"))

N8N_BASE_URL = os.environ.get("N8N_BASE_URL", "http://n8n:5678")
N8N_RENDER_WEBHOOK = os.environ.get("N8N_RENDER_WEBHOOK", "/webhook/pipeline-run")
N8N_RUN_WEBHOOK = os.environ.get("N8N_RUN_WEBHOOK", "/webhook/pipeline-run")
N8N_WEBHOOK_SECRET = os.environ.get("N8N_WEBHOOK_SECRET", "")
N8N_CALLBACK_SECRET = os.environ.get("N8N_CALLBACK_SECRET", "")
N8N_API_KEY = os.environ.get("N8N_API_KEY", "")

PUBLIC_API_PREFIX = "/api"
FRONTEND_DIST = Path(os.environ.get("FRONTEND_DIST", str(BASE_DIR / "frontend" / "dist")))

for _key, _val in (("STUDIO_SECRET_KEY", SECRET_KEY), ("STUDIO_ENCRYPTION_KEY", ENCRYPTION_KEY)):
    if not _val:
        raise RuntimeError(f"Missing required environment variable: {_key}")
if len(SECRET_KEY) < 32:
    raise RuntimeError("STUDIO_SECRET_KEY must be at least 32 characters")
