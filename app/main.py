from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import inspect, literal, text
from sqlalchemy.engine import Engine
from sqlalchemy import Boolean, Date, DateTime, Float, Integer, JSON, Numeric, String

from .config import FRONTEND_DIST
from .db import SessionLocal, engine
from .models import Base
from . import models_runs  # noqa: F401  (register additive run/callback tables)
from .routers import auth, content, media, projects, prompts, review, social, system, workflows, render_jobs, v1, providers, webhooks, test_studio, costs, style_templates, production_runs, pipeline
from .services.mcp import router as mcp_router
from .services.integrations import n8n_recent_executions

logging.basicConfig(level=logging.INFO)
log = logging.getLogger("studio")


def _ensure_schema() -> None:
    """Create missing tables and additively add missing columns.

    ``create_all`` never alters existing tables, and the database has drifted
    ahead of older deployments (new model columns). This keeps upgrades
    non-destructive and idempotent.
    """
    insp = inspect(engine)
    with engine.begin() as conn:
        for table in Base.metadata.tables.values():
            if not insp.has_table(table.name):
                continue
            existing = {c["name"]: c for c in insp.get_columns(table.name)}
            for column in table.columns:
                if column.name in existing:
                    continue
                dtype = column.type.compile(dialect=engine.dialect)
                statement = f'ALTER TABLE "{table.name}" ADD COLUMN IF NOT EXISTS "{column.name}" {dtype}'
                default_sql = None
                if column.default is not None and not callable(column.default.arg):
                    default_sql = literal(column.default.arg).compile(
                        dialect=engine.dialect, compile_kwargs={"literal_binds": True}
                    )
                    statement += f" DEFAULT {default_sql}"
                if not column.nullable and default_sql is None:
                    # Existing rows need a value before NOT NULL can be applied.
                    if isinstance(column.type, Boolean):
                        fallback = "FALSE"
                    elif isinstance(column.type, (DateTime, Date)):
                        fallback = "NOW()"
                    elif isinstance(column.type, (Integer, Float, Numeric)):
                        fallback = "0"
                    elif isinstance(column.type, JSON):
                        fallback = "'{}'"
                    else:
                        fallback = "''"
                    conn.execute(text(
                        f'ALTER TABLE "{table.name}" ADD COLUMN IF NOT EXISTS "{column.name}" {dtype}'
                    ))
                    conn.execute(text(
                        f'UPDATE "{table.name}" SET "{column.name}" = {fallback} WHERE "{column.name}" IS NULL'
                    ))
                    conn.execute(text(
                        f'ALTER TABLE "{table.name}" ALTER COLUMN "{column.name}" SET NOT NULL'
                    ))
                    continue
                if not column.nullable:
                    statement += " NOT NULL"
                conn.execute(text(statement))
        Base.metadata.create_all(bind=engine)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    os.makedirs("/opt/ai-studio/data/media", exist_ok=True)
    _ensure_schema()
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
app.include_router(mcp_router)
app.include_router(test_studio.router)
app.include_router(costs.router)
app.include_router(style_templates.router)
app.include_router(production_runs.router)
app.include_router(pipeline.router)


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
        resp = FileResponse(dist / "index.html")
        resp.headers["Cache-Control"] = "no-store"
        return resp


@app.exception_handler(Exception)
async def unhandled(request, exc: Exception):
    import logging
    from fastapi import Request

    logging.getLogger("studio").exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content={"code": "internal_error", "message": "Unexpected server error"})
