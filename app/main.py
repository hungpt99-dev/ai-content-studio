from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from .config import FRONTEND_DIST
from .db import SessionLocal, engine
from .models import Base
from .routers import auth, content, media, projects, prompts, review, social, system, workflows, render_jobs, v1, providers, webhooks, mcp
from .services.integrations import n8n_recent_executions

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("studio")


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs("/opt/ai-studio/data/media", exist_ok=True)
    if os.environ.get("AUTO_CREATE_TABLES", "1") == "1":
        Base.metadata.create_all(bind=engine)
        log.info("studio tables ensured")
    yield


app = FastAPI(title="AI Content Studio", version="1.0.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[os.environ.get("STUDIO_ORIGIN", "*")],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth.router)
app.include_router(projects.router)
app.include_router(content.router)
app.include_router(review.router)
app.include_router(prompts.router)
app.include_router(workflows.router)
app.include_router(media.router)
app.include_router(social.router)
app.include_router(system.router)
app.include_router(render_jobs.router)
app.include_router(v1.router)
app.include_router(providers.router)
app.include_router(webhooks.router)
app.include_router(mcp.router)


@app.get("/api/health")
def health():
    db = SessionLocal()
    try:
        from .models import Project, User

        users = db.query(User).count()
        projects = db.query(Project).count()
    finally:
        db.close()
    n8n = n8n_recent_executions(1)
    return {
        "status": "ok" if users and projects else "degraded",
        "database": "up",
        "users": users,
        "projects": projects,
        "renderer": "reachable" if RENDERER_PATH.exists() else "unconfigured",
        "n8n_executions_visible": len(n8n) > 0,
    }


RENDERER_PATH = Path("/opt/top5-render/renders")


@app.middleware("http")
async def hardening_middleware(request, call_next):
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("X-Frame-Options", "DENY")
    response.headers.setdefault("Referrer-Policy", "no-referrer")
    response.headers.setdefault("Permissions-Policy", "geolocation=(), microphone=(), camera=()")
    if request.method == "POST" and int(request.headers.get("content-length") or 0) > 25 * 1024 * 1024:
        response = JSONResponse(status_code=413, content={"code": "payload_too_large"})
    return response


# SPA fallback + static assets
dist = FRONTEND_DIST
if dist.exists():
    assets = dist / "assets"
    if assets.exists():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}")
    def spa(full_path: str):
        candidate = dist / full_path
        if full_path and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(dist / "index.html")


@app.exception_handler(Exception)
async def unhandled(request, exc: Exception):
    import logging
    from fastapi import Request

    logging.getLogger("studio").exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"code": "internal_error", "message": "Unexpected server error"})
