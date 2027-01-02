"""Deterministic test environment defaults (no live deployment values)."""
from __future__ import annotations

import atexit
import os
import shutil
import tempfile
from pathlib import Path

_TMP = Path(tempfile.mkdtemp(prefix="ai-studio-tests-"))
atexit.register(shutil.rmtree, _TMP, ignore_errors=True)

os.environ.setdefault("STUDIO_SECRET_KEY", "t" * 64)
os.environ.setdefault("STUDIO_ENCRYPTION_KEY", "MDEyMzQ1Njc4OWFiY2RlZjAxMjM0NTY3ODlhYmNkZWY=")
os.environ.setdefault("N8N_WEBHOOK_SECRET", "test-webhook-secret")
os.environ.setdefault("N8N_CALLBACK_SECRET", "test-callback-secret")
os.environ.setdefault("STUDIO_DATA_DIR", str(_TMP / "data"))
os.environ.setdefault("RENDERS_DIR", str(_TMP / "renders"))
os.environ.setdefault("RENDERER_TOKEN_FILE", str(_TMP / "renderer-token"))
os.environ.setdefault("RENDERER_URL", "http://renderer.test:8080")
os.environ.setdefault("N8N_BASE_URL", "http://n8n.test:5678")
os.environ.setdefault("FRONTEND_DIST", str(_TMP / "frontend-dist"))
os.environ.setdefault(
    "DATABASE_URL",
    "postgresql+psycopg://test:test@127.0.0.1:1/unconfigured_test?options=-csearch_path%3Dstudio",
)

Path(os.environ["RENDERS_DIR"]).mkdir(parents=True, exist_ok=True)
Path(os.environ["STUDIO_DATA_DIR"]).mkdir(parents=True, exist_ok=True)
