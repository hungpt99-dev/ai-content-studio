"""Minimal Model Context Protocol surface over HTTP.

JSON-RPC 2.0: POST /api/mcp with {"jsonrpc":"2.0","id":...,"method":"tools/list"}
or {"method":"tools/call","params":{"name":...,"arguments":{...}}}.

Tools are read-mostly: list projects/content, inspect render/publish jobs, and
queue a render. Writes still require a valid app session (cookie or bearer).
"""
from __future__ import annotations

import uuid
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel
from sqlalchemy import select

from ..db import get_db
from ..models import ContentItem, Project, RenderJob, User, VideoVersion
from ..security import current_user
from .render_queue import enqueue_render

router = APIRouter(prefix="/api/mcp", tags=["mcp"])

TOOL_NAMES = [
    "list_projects",
    "list_content",
    "get_content",
    "get_render_job",
    "queue_render",
]


class JsonRPCIn(BaseModel):
    jsonrpc: str = "2.0"
    id: Any = None
    method: str
    params: dict[str, Any] | None = None


def _result(result: Any) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "result": result}


def _error(code: int, message: str, id_: Any = None) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "error": {"code": code, "message": message}, "id": id_}


def _user_projects(db, user: User) -> list[Project]:
    from ..models import ProjectMember

    ids = db.scalars(select(ProjectMember.project_id).where(ProjectMember.user_id == user.id)).all()
    return list(db.scalars(select(Project).where(Project.id.in_(ids)))) if ids else []


def _tool(name: str, args: dict[str, Any], db, user: User) -> Any:
    if name == "list_projects":
        return [{"id": str(p.id), "name": p.name, "slug": p.slug} for p in _user_projects(db, user)]
    if name == "list_content":
        project_id = uuid.UUID(args["project_id"])
        rows = db.scalars(select(ContentItem).where(ContentItem.project_id == project_id)
                         .order_by(ContentItem.created_at.desc()).limit(int(args.get("limit", 50)))).all()
        return [{"id": str(c.id), "title": c.title, "status": c.status, "current_version": c.current_version}
                for c in rows]
    if name == "get_content":
        content_id = uuid.UUID(args["content_id"])
        content = db.get(ContentItem, content_id)
        if content is None:
            raise HTTPException(404, {"code": "content_not_found"})
        return {"id": str(content.id), "title": content.title, "status": content.status,
                "current_version": content.current_version, "project_id": str(content.project_id)}
    if name == "get_render_job":
        job = db.get(RenderJob, uuid.UUID(args["job_id"]))
        if job is None:
            raise HTTPException(404, {"code": "render_job_not_found"})
        return {"id": str(job.id), "status": job.status, "scope": job.scope, "attempt": job.attempt,
                "error": job.error, "output_path": job.output_path, "render_hash": job.render_hash}
    if name == "queue_render":
        content_id = uuid.UUID(args["content_id"])
        content = db.get(ContentItem, content_id)
        if content is None:
            raise HTTPException(404, {"code": "content_not_found"})
        job = enqueue_render(db, content.id, scope=str(args.get("scope", "full")),
                            operations=args.get("operations") or {}, max_attempts=int(args.get("max_attempts", 3)))
        return {"id": str(job.id), "status": job.status, "scope": job.scope}
    raise HTTPException(404, {"code": "tool_not_found", "tool": name})


@router.post("")
async def handle_jsonrpc(payload: JsonRPCIn, request: Request, user: User = Depends(current_user),
                        db=Depends(get_db)):
    if payload.method == "tools/list":
        return _result({"tools": [{"name": n, "description": f"AI Content Studio tool: {n}"}
                                 for n in TOOL_NAMES]})
    if payload.method == "tools/call":
        params = payload.params or {}
        name = params.get("name")
        if not name:
            return _error(-32602, "tool name required", payload.id)
        try:
            return _result(_tool(name, params.get("arguments") or {}, db, user))
        except HTTPException as exc:
            return _error(exc.status_code, str(exc.detail), payload.id)
        except Exception as exc:  # noqa: BLE001
            return _error(-32603, str(exc), payload.id)
    return _error(-32601, "method not found", payload.id)