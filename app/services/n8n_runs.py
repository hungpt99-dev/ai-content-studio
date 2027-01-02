"""n8n trigger/callback client and production-run ledger.

Studio never executes production steps itself. It creates a run, calls the n8n webhook,
and applies signed callbacks. Approval and publish authorization stay in Studio: callbacks
may report state, but cannot approve a video or authorize a social post.

Callback signing (shared with the n8n workflow):
  X-N8N-Timestamp: unix seconds
  X-N8N-Signature: sha256=<hex HMAC-SHA256(secret, timestamp + "." + raw_body)>
The callback path also carries an unguessable run token; the token is not a substitute for
the HMAC. Repeat deliveries are de-duplicated by delivery_id.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import time
import urllib.error
import urllib.request
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ..config import N8N_BASE_URL, N8N_CALLBACK_SECRET, N8N_RUN_WEBHOOK, N8N_WEBHOOK_SECRET, RENDERS_DIR
from ..models import (
    ApprovalRecord,
    ContentItem,
    ContentVersion,
    MediaAsset,
    Project,
    ProjectMember,
    QCReport,
    Template,
    User,
    VideoVersion,
    utcnow,
)
from ..models_runs import CallbackEvent, ProductionRun, ProductionRunStep
from .integrations import probe_media

TERMINAL_RUN_STATUS = {"succeeded", "failed", "cancelled", "blocked"}


class RunError(Exception):
    def __init__(self, code: str, message: str, status: int = 400):
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


def _utcnow() -> datetime:
    return utcnow()


def new_callback_token() -> str:
    return secrets.token_urlsafe(24)


def sign_callback(secret: str, timestamp: str, raw_body: bytes) -> str:
    mac = hmac.new(secret.encode(), f"{timestamp}.".encode() + raw_body, hashlib.sha256).hexdigest()
    return f"sha256={mac}"


def verify_callback(secret: str, timestamp: str | None, signature: str | None, raw_body: bytes) -> bool:
    if not secret or not timestamp or not signature:
        return False
    try:
        ts = int(timestamp)
    except ValueError:
        return False
    if abs(time.time() - ts) > 300:
        return False
    expected = sign_callback(secret, timestamp, raw_body)
    return hmac.compare_digest(expected, signature)


def _post_json(url: str, payload: dict[str, Any], *, headers: dict[str, str] | None = None, timeout: int = 15) -> tuple[int, dict[str, Any] | str]:
    data = json.dumps(payload, separators=(",", ":"), default=str).encode()
    hdrs = {"Content-Type": "application/json", "Accept": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, headers=hdrs, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            body = resp.read().decode("utf-8", "replace")
            try:
                parsed: dict[str, Any] | str = json.loads(body) if body else {}
            except json.JSONDecodeError:
                parsed = body
            return resp.status, parsed
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", "replace")
        try:
            parsed: dict[str, Any] | str = json.loads(body) if body else {}
        except json.JSONDecodeError:
            parsed = body
        return exc.code, parsed
    except Exception as exc:  # noqa: BLE001 - caller turns transport into a run error
        return 0, str(exc)


def _webhook_url(path: str) -> str:
    return f"{N8N_BASE_URL.rstrip('/')}{path}"


def _n8n_headers() -> dict[str, str]:
    headers: dict[str, str] = {}
    if N8N_WEBHOOK_SECRET:
        headers["X-Studio-Token"] = N8N_WEBHOOK_SECRET
    if os.environ.get("N8N_API_KEY"):
        headers["X-N8N-API-KEY"] = os.environ["N8N_API_KEY"]
    return headers


def _step_or_create(db: Session, run: ProductionRun, step_key: str, *, order_index: int | None = None,
                   step_name: str | None = None, step_type: str | None = None,
                   attempt: int | None = None) -> ProductionRunStep:
    attempt = attempt or run.attempt
    row = db.scalar(
        select(ProductionRunStep).where(
            ProductionRunStep.run_id == run.id,
            ProductionRunStep.step_key == step_key,
            ProductionRunStep.attempt == attempt,
        )
    )
    if row is None:
        row = ProductionRunStep(
            run_id=run.id, step_key=step_key, step_name=step_name or step_key, step_type=step_type,
            order_index=order_index if order_index is not None else 999, attempt=attempt,
        )
        db.add(row)
        db.flush()
    return row


def _set_status(run: ProductionRun, status: str) -> None:
    run.status = status
    run.updated_at = _utcnow()


def _ensure_content_version(db: Session, content: ContentItem, user: User | None = None) -> ContentVersion:
    cv = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id)
        .order_by(ContentVersion.version.desc()).limit(1)
    )
    if cv is not None:
        return cv
    cv = ContentVersion(content_id=content.id, version=1, status="DRAFT", created_by=user.id if user else None,
                       changed_fields=["run_start"])
    db.add(cv)
    db.flush()
    return cv


def _current_content_version_id(db: Session, content: ContentItem) -> uuid.UUID | None:
    cv = db.scalar(
        select(ContentVersion).where(ContentVersion.content_id == content.id)
        .order_by(ContentVersion.version.desc()).limit(1)
    )
    return cv.id if cv else None


def _invalidate_approvals(db: Session, content_id: uuid.UUID, reason: str) -> int:
    rows = db.scalars(
        select(ApprovalRecord).where(ApprovalRecord.content_id == content_id, ApprovalRecord.invalidated_at.is_(None))
    ).all()
    now = _utcnow()
    for row in rows:
        row.invalidated_at = now
        row.invalidation_reason = reason
    return len(rows)


def _register_video(db: Session, run: ProductionRun, content: ContentItem, output: dict[str, Any]) -> VideoVersion | None:
    path = output.get("video_path") or output.get("file") or output.get("output_path")
    if not path:
        return None
    try:
        resolved = Path(str(path)).resolve()
        renders_root = RENDERS_DIR.resolve()
        if resolved == renders_root or renders_root not in resolved.parents:
            return None
    except (OSError, ValueError):
        return None
    if not os.path.exists(str(path)):
        return None
    meta = probe_media(str(path))
    render_hash = output.get("render_hash") or hashlib.sha256(open(str(path), "rb").read()).hexdigest()
    existing_video = db.scalar(
        select(VideoVersion)
        .where(VideoVersion.content_id == content.id, VideoVersion.render_hash == render_hash)
        .order_by(VideoVersion.version.desc())
        .limit(1)
    )
    if existing_video is not None:
        run.content_version_id = existing_video.content_version_id
        return existing_video
    current = _ensure_content_version(db, content)
    next_version = current.version + 1
    content_template_id = (
        run.template_id
        if run.template_id is not None and db.get(Template, run.template_id) is not None
        else None
    )
    cv = ContentVersion(
        content_id=content.id, version=next_version, status="READY_FOR_REVIEW",
        script=current.script, storyboard=current.storyboard, research=current.research, assets=current.assets,
        template_id=content_template_id, render_hash=render_hash, render_status="rendered",
        qc_status="passed" if output.get("qc_pass") else "failed",
        qc_report=output.get("qc") or {}, created_by=run.requested_by,
        changed_fields=["render", "n8n_callback"],
    )
    db.add(cv)
    db.flush()
    try:
        filesize = os.path.getsize(str(path))
    except OSError:
        filesize = None
    video = VideoVersion(
        content_id=content.id, content_version_id=cv.id, version=next_version,
        render_job_id=None, storage_path=str(path), mime_type="video/mp4",
        width=output.get("width") or meta.get("width"), height=output.get("height") or meta.get("height"),
        duration_seconds=output.get("duration_seconds") or meta.get("duration_seconds"),
        filesize_bytes=filesize,
        render_hash=render_hash, template_version=run.template_version,
        status="ready" if output.get("qc_pass") else "failed",
    )
    db.add(video)
    db.flush()
    qc_payload = output.get("qc") if isinstance(output.get("qc"), dict) else {}
    db.add(QCReport(
        video_version_id=video.id,
        status="passed" if output.get("qc_pass") else "failed",
        checks=qc_payload.get("checks") if isinstance(qc_payload.get("checks"), dict) else qc_payload,
        summary=(
            "Automated QC passed: resolution, duration, audio stream and captions."
            if output.get("qc_pass") else
            "; ".join(str(x) for x in (qc_payload.get("failures") or ["Automated QC failed"]))
        ),
    ))
    # Reuse the media-asset pattern used by the render worker.
    asset = db.scalar(select(MediaAsset).where(MediaAsset.storage_path == str(path)))
    if asset is None:
        asset = MediaAsset(
            org_id=run.org_id, project_id=run.project_id, kind="video",
            file_name=str(path).rsplit("/", 1)[-1], mime_type="video/mp4",
            storage_path=str(path), sha256=render_hash, verification_status="verified",
            license="self-generated", created_by=run.requested_by,
        )
        db.add(asset)
        db.flush()
    cv.video_asset_id = asset.id
    content.current_version = next_version
    content.status = "READY_FOR_REVIEW" if output.get("qc_pass") else "REVISION_REQUIRED"
    _invalidate_approvals(db, content.id, "new video version from n8n run")
    run.content_version_id = cv.id
    return video


def _apply_content_outputs(db: Session, run: ProductionRun, step_key: str, output: dict[str, Any]) -> None:
    """Persist script/storyboard/assets outputs onto the current content version."""
    content = db.get(ContentItem, run.content_id)
    if content is None:
        return
    cv = _ensure_content_version(db, content)
    changed = list(cv.changed_fields or [])
    apply_script = step_key in {"script", "render", "render_video"}
    apply_storyboard = step_key in {"storyboard", "render", "render_video"}
    apply_assets = step_key in {"assets", "render", "render_video"}
    if apply_script and isinstance(output.get("script"), dict) and output["script"]:
        cv.script = output["script"]
        if "script" not in changed:
            changed.append("script")
    if apply_storyboard and isinstance(output.get("storyboard"), dict) and output["storyboard"]:
        cv.storyboard = output["storyboard"]
        if "storyboard" not in changed:
            changed.append("storyboard")
    if apply_assets and isinstance(output.get("assets"), list) and output["assets"]:
        cv.assets = output["assets"]
        if "assets" not in changed:
            changed.append("assets")
    if changed:
        cv.changed_fields = changed
        db.flush()


def _process_step(db: Session, run: ProductionRun, payload: dict[str, Any]) -> None:
    step_key = payload.get("step_key") or payload.get("step")
    if not step_key:
        return
    status = payload.get("status") or payload.get("step_status")
    output = payload.get("output") if isinstance(payload.get("output"), dict) else {}
    error = payload.get("error")
    attempt = int(payload.get("attempt") or run.attempt)
    order = payload.get("order_index")
    row = _step_or_create(db, run, str(step_key), order_index=order if isinstance(order, int) else None,
                         step_name=payload.get("step_name"), step_type=payload.get("step_type"), attempt=attempt)
    row.input_data = payload.get("input") if isinstance(payload.get("input"), dict) else row.input_data or {}
    row.output_data = output or row.output_data or {}
    if status in ("completed", "succeeded"):
        _apply_content_outputs(db, run, str(step_key), output)
    if status in ("started", "running"):
        row.status = "running"
        row.started_at = row.started_at or _utcnow()
    elif status in ("completed", "succeeded"):
        row.status = "succeeded"
        row.finished_at = _utcnow()
        if row.started_at:
            row.duration_ms = int((row.finished_at - row.started_at).total_seconds() * 1000)
        if str(step_key) in {"render", "render_video"} and output.get("video_path"):
            content = db.get(ContentItem, run.content_id)
            if content is not None:
                _apply_content_outputs(db, run, str(step_key), output)
                video = _register_video(db, run, content, output)
                if video is not None:
                    row.output_data = {**output, "video_version_id": str(video.id), "video_version": video.version}
                    now = _utcnow()
                    upstream = db.scalars(
                        select(ProductionRunStep).where(
                            ProductionRunStep.run_id == run.id,
                            ProductionRunStep.attempt == run.attempt,
                            ProductionRunStep.step_key.in_(["analyze", "research", "script", "assets", "storyboard", "tts"]),
                            ProductionRunStep.status.in_(["pending", "running"]),
                        )
                    ).all()
                    for up in upstream:
                        up.status = "succeeded"
                        up.started_at = up.started_at or now
                        up.finished_at = now
                        up.error = None
                        if up.step_key == "script" and isinstance(output.get("script"), dict):
                            up.output_data = {"script": output["script"]}
                        elif up.step_key == "storyboard" and isinstance(output.get("storyboard"), dict):
                            up.output_data = {"storyboard": output["storyboard"]}
                        elif up.step_key == "assets" and isinstance(output.get("assets"), list):
                            up.output_data = {"assets": output["assets"]}
                        elif up.step_key == "tts":
                            up.output_data = {
                                "tts_status": output.get("tts_status"),
                                "audio_path": output.get("audio_path"),
                            }
                    qc_step = db.scalar(
                        select(ProductionRunStep).where(
                            ProductionRunStep.run_id == run.id,
                            ProductionRunStep.attempt == run.attempt,
                            ProductionRunStep.step_key == "qc",
                        )
                    )
                    if qc_step is not None and qc_step.status == "pending":
                        qc_passed = bool(output.get("qc_pass"))
                        qc_step.status = "succeeded" if qc_passed else "failed"
                        qc_step.started_at = qc_step.started_at or now
                        qc_step.finished_at = now
                        qc_step.output_data = {
                            "qc_pass": qc_passed,
                            "qc": output.get("qc") or {},
                        }
                        if not qc_passed:
                            qc_step.error = "renderer QC failed"
                            _set_status(run, "failed")
                            run.error = "renderer QC failed"
                            run.finished_at = now
    elif status in ("failed", "error"):
        row.status = "failed"
        row.error = str(error or "step failed")[:2000]
        row.finished_at = _utcnow()
    elif status in ("waiting", "awaiting_approval"):
        row.status = "waiting"
    elif status in ("blocked", "skipped", "cancelled"):
        row.status = status
    if payload.get("cost_usd") is not None:
        try:
            row.cost_usd = float(payload["cost_usd"])
        except (TypeError, ValueError):
            pass
    run.cost_actual_usd = float(
        db.scalar(
            select(func.coalesce(func.sum(ProductionRunStep.cost_usd), 0)).where(
                ProductionRunStep.run_id == run.id, ProductionRunStep.attempt == run.attempt
            )
        ) or 0
    )


def apply_callback(db: Session, run: ProductionRun, payload: dict[str, Any], *, delivery_id: str,
                  signature_valid: bool) -> tuple[bool, str]:
    """Apply a signed n8n callback. Returns (already_seen, message)."""
    event = str(payload.get("event") or payload.get("type") or "unknown")
    existing = db.scalar(select(CallbackEvent).where(CallbackEvent.delivery_id == delivery_id))
    if existing is not None:
        return True, "duplicate_delivery"

    cb = CallbackEvent(run_id=run.id, delivery_id=delivery_id, event=event, payload=payload,
                      signature_valid=signature_valid)
    db.add(cb)
    db.flush()

    if not signature_valid:
        cb.error = "invalid_signature"
        cb.processed_at = _utcnow()
        db.commit()
        return False, "invalid_signature"

    try:
        if event == "run.started":
            _set_status(run, "running")
            run.started_at = run.started_at or _utcnow()
            if payload.get("n8n_execution_id"):
                run.n8n_execution_id = str(payload["n8n_execution_id"])
        elif event == "step.completed" or event == "step.failed" or event == "step.started":
            _process_step(db, run, payload)
            if event == "step.failed":
                _set_status(run, "failed")
                run.error = str(payload.get("error") or "step failed")[:2000]
                run.finished_at = _utcnow()
        elif event == "approval.requested":
            _process_step(db, run, {**payload, "status": payload.get("status") or "waiting"})
            _set_status(run, "awaiting_approval")
            run.current_step = payload.get("step_key") or run.current_step
        elif event == "approval.resolved":
            # The decision itself is recorded by an authorized Studio user; this callback
            # only carries the fact that n8n resumed. Keep the run moving but do not invent
            # an approval here.
            _set_status(run, "running")
            run.current_step = payload.get("step_key") or run.current_step
        elif event == "publish.requested":
            _set_status(run, "blocked")
            run.error = "Publishing is disabled; no social adapter is configured."
            run.finished_at = _utcnow()
        elif event == "publish.result":
            _set_status(run, str(payload.get("status") or "blocked"))
            run.error = payload.get("error")
            run.finished_at = _utcnow()
        elif event in ("run.completed", "run.succeeded"):
            _set_status(run, "succeeded")
            run.finished_at = _utcnow()
        elif event in ("run.failed", "run.error"):
            _set_status(run, "failed")
            run.error = str(payload.get("error") or "run failed")[:2000]
            run.finished_at = _utcnow()
        elif event == "run.cancelled":
            _set_status(run, "cancelled")
            run.finished_at = _utcnow()
        else:
            cb.error = f"unknown_event:{event}"
        cb.processed_at = _utcnow()
        db.commit()
        return False, event
    except Exception as exc:  # noqa: BLE001 - do not leave a partial run mutated
        db.rollback()
        return False, f"callback_error: {exc}"


def _load_visible_run(db: Session, user: User, run_id: uuid.UUID) -> ProductionRun:
    run = db.get(ProductionRun, run_id)
    if run is None:
        raise RunError("run_not_found", "Production run not found", 404)
    if user.global_role in ("owner", "admin"):
        return run
    member = db.scalar(select(ProjectMember).where(ProjectMember.project_id == run.project_id, ProjectMember.user_id == user.id))
    if member is None:
        raise RunError("project_access_denied", "You do not have access to this project", 403)
    return run


def create_run(*, db: Session, project: Project, content: ContentItem, user: User,
              template_id: str | None = None, template_version: str = "1.0.0",
              topic: str | None = None, assets: list[Any] | None = None,
              idempotency_key: str | None = None, callback_url: str | None = None,
              callback_token: str | None = None,
              n8n_workflow_id: str | None = None, n8n_workflow_version: str | None = None,
              n8n_workflow_checksum: str | None = None) -> ProductionRun:
    existing = None
    if idempotency_key:
        existing = db.scalar(select(ProductionRun).where(ProductionRun.idempotency_key == idempotency_key))
        if existing is not None:
            return existing
    token = callback_token or new_callback_token()
    run = ProductionRun(
        org_id=project.org_id, project_id=project.id, content_id=content.id,
        template_id=uuid.UUID(template_id) if template_id else None,
        template_version=template_version, content_version_id=_current_content_version_id(db, content),
        topic=topic, assets=assets or [], status="queued", attempt=1,
        trigger_type="manual", idempotency_key=idempotency_key or f"studio-{uuid.uuid4()}",
        requested_by=user.id, callback_token=token,
        n8n_workflow_id=n8n_workflow_id, n8n_workflow_version=n8n_workflow_version,
        n8n_workflow_checksum=n8n_workflow_checksum,
    )
    db.add(run)
    db.flush()
    # Seed the step ledger so the UI has a stable plan before n8n replies.
    steps = [
        ("analyze", "Analyze reference / input", "analyze"),
        ("research", "Research", "research"),
        ("script", "Script", "script"),
        ("assets", "Assets", "assets"),
        ("storyboard", "Storyboard", "storyboard"),
        ("tts", "TTS", "tts"),
        ("render", "Render", "render"),
        ("qc", "QC", "qc"),
        ("approval", "Approval", "approval"),
        ("publish", "Publish", "publish"),
    ]
    for idx, (key, name, typ) in enumerate(steps):
        db.add(ProductionRunStep(run_id=run.id, order_index=idx, step_key=key, step_name=name,
                                step_type=typ, status="pending", attempt=1))
    db.flush()

    if not N8N_CALLBACK_SECRET or not N8N_WEBHOOK_SECRET:
        run.status = "failed"
        run.error = "n8n webhook/callback secrets are not configured; refusing to start an n8n run."
        run.finished_at = _utcnow()
        db.commit()
        return run

    payload = {
        "run_id": str(run.id), "attempt": run.attempt, "content_id": str(content.id),
        "project_id": str(project.id),
        "template_id": str(run.template_id) if run.template_id else None,
        "template_version": run.template_version, "topic": topic, "assets": assets or [],
        "idempotency_key": run.idempotency_key, "callback_url": callback_url or "",
        "callback_token": token,
    }
    status, body = _post_json(_webhook_url(N8N_RUN_WEBHOOK), payload, headers=_n8n_headers(), timeout=20)
    if status >= 200 and status < 300:
        run.status = "running"
        run.started_at = _utcnow()
        if isinstance(body, dict):
            if body.get("id"):
                run.n8n_execution_id = str(body["id"])
            elif body.get("execution_id"):
                run.n8n_execution_id = str(body["execution_id"])
    else:
        run.status = "failed"
        run.error = f"n8n webhook failed ({status}): {str(body)[:1000]}"
        run.finished_at = _utcnow()
    db.commit()
    return run


def notify_resume(run: ProductionRun, user: User, decision: str, notes: str | None = None) -> dict[str, Any]:
    """Best-effort n8n resume after a Studio approval decision.

    The app's ledger is authoritative; if n8n cannot resume (no webhook/API key), the
    approval is still recorded and the UI reports the resume as unavailable.
    """
    if not N8N_WEBHOOK_SECRET:
        return {"ok": False, "reason": "n8n webhook secret not configured"}
    payload = {
        "run_id": str(run.id), "attempt": run.attempt,
        "n8n_execution_id": run.n8n_execution_id, "decision": decision, "notes": notes,
        "resumed_by": str(user.id),
    }
    status, body = _post_json(_webhook_url("/webhook/pipeline-resume"), payload,
                             headers=_n8n_headers(), timeout=10)
    return {"ok": 200 <= status < 300, "status": status, "body": body}


def approve_run(db: Session, run: ProductionRun, user: User, decision: str, notes: str | None = None) -> ApprovalRecord:
    if decision not in {"approved", "rejected", "changes_requested"}:
        raise RunError("invalid_decision", "Unsupported decision", 400)
    content = db.get(ContentItem, run.content_id)
    if content is None:
        raise RunError("content_not_found", "Content not found", 404)
    video = db.scalar(
        select(VideoVersion).where(VideoVersion.content_id == content.id)
        .order_by(VideoVersion.version.desc()).limit(1)
    )
    if video is None:
        raise RunError("video_not_found", "No rendered video is available for approval", 409)
    if run.status not in {"awaiting_approval", "running"}:
        raise RunError("run_not_awaiting_approval", "Run is not waiting for approval", 409)
    # One active approval per video version; supersede any older active row.
    db.execute(
        update(ApprovalRecord)
        .where(ApprovalRecord.video_version_id == video.id, ApprovalRecord.invalidated_at.is_(None))
        .values(invalidated_at=_utcnow(), invalidation_reason="superseded by new decision")
    )
    record = ApprovalRecord(
        content_id=content.id, video_version_id=video.id, requested_by=run.requested_by,
        decided_by=user.id, decision=decision, notes=notes,
    )
    db.add(record)
    content.status = "APPROVED" if decision == "approved" else "REVISION_REQUIRED"
    _set_status(run, "running" if decision == "approved" else "failed")
    if decision == "approved":
        run.current_step = "approval"
    else:
        run.error = notes or decision
        run.finished_at = _utcnow()
    db.commit()
    return record


def retry_run(db: Session, run: ProductionRun, user: User, callback_url: str | None = None) -> ProductionRun:
    if run.status not in {"failed", "blocked"}:
        raise RunError("not_retryable", "Only failed or blocked runs can be retried", 400)
    content = db.get(ContentItem, run.content_id)
    if content is None:
        raise RunError("content_not_found", "Content not found", 404)
    new_run = ProductionRun(
        org_id=run.org_id, project_id=run.project_id, content_id=run.content_id,
        template_id=run.template_id, template_version=run.template_version,
        content_version_id=_current_content_version_id(db, content), topic=run.topic, assets=run.assets,
        status="queued", attempt=run.attempt + 1, parent_run_id=run.id,
        trigger_type="retry", idempotency_key=f"{run.idempotency_key}-retry-{run.attempt + 1}-{uuid.uuid4().hex[:8]}",
        requested_by=user.id, callback_token=new_callback_token(),
        n8n_workflow_id=run.n8n_workflow_id, n8n_workflow_version=run.n8n_workflow_version,
        n8n_workflow_checksum=run.n8n_workflow_checksum,
    )
    db.add(new_run)
    db.flush()
    # Clone the step plan with attempt numbers, preserving the old attempt as history.
    for old in db.scalars(select(ProductionRunStep).where(ProductionRunStep.run_id == run.id).order_by(ProductionRunStep.order_index)).all():
        db.add(ProductionRunStep(
            run_id=new_run.id, order_index=old.order_index, step_key=old.step_key,
            step_name=old.step_name, step_type=old.step_type, status="pending", attempt=new_run.attempt,
        ))
    db.flush()
    if not N8N_CALLBACK_SECRET or not N8N_WEBHOOK_SECRET:
        new_run.status = "failed"
        new_run.error = "n8n webhook/callback secrets are not configured."
        new_run.finished_at = _utcnow()
        db.commit()
        return new_run
    payload = {
        "run_id": str(new_run.id), "attempt": new_run.attempt, "content_id": str(content.id),
        "template_id": str(new_run.template_id) if new_run.template_id else None,
        "template_version": new_run.template_version, "topic": new_run.topic, "assets": new_run.assets or [],
        "idempotency_key": new_run.idempotency_key, "callback_url": callback_url or "",
        "callback_token": new_run.callback_token, "retry_of": str(run.id),
    }
    status, body = _post_json(_webhook_url(N8N_RUN_WEBHOOK), payload, headers=_n8n_headers(), timeout=20)
    if 200 <= status < 300:
        new_run.status = "running"
        new_run.started_at = _utcnow()
        if isinstance(body, dict) and body.get("id"):
            new_run.n8n_execution_id = str(body["id"])
    else:
        new_run.status = "failed"
        new_run.error = f"n8n webhook failed ({status}): {str(body)[:1000]}"
        new_run.finished_at = _utcnow()
    db.commit()
    return new_run


def cancel_run(db: Session, run: ProductionRun, user: User) -> ProductionRun:
    if run.status not in {"queued", "running", "awaiting_approval"}:
        raise RunError("not_cancellable", "Only queued/running/awaiting runs can be cancelled", 409)
    now = _utcnow()
    # Best-effort n8n cancellation; the ledger is authoritative and always updated.
    if N8N_WEBHOOK_SECRET:
        _post_json(_webhook_url("/webhook/pipeline-cancel"),
                   {"run_id": str(run.id), "n8n_execution_id": run.n8n_execution_id,
                    "reason": "cancelled by user"},
                   headers=_n8n_headers(), timeout=10)
    run.status = "cancelled"
    run.finished_at = now
    run.error = "cancelled by user"
    for row in db.scalars(select(ProductionRunStep).where(ProductionRunStep.run_id == run.id)).all():
        if row.status in {"pending", "running", "waiting"}:
            row.status = "cancelled"
            row.finished_at = now
    db.commit()
    return run


def _version_number(value: Any) -> int | None:
    try:
        return int(str(value))
    except (TypeError, ValueError):
        return None


def run_out(db: Session, run: ProductionRun) -> dict[str, Any]:
    steps = db.scalars(select(ProductionRunStep).where(ProductionRunStep.run_id == run.id)
                      .order_by(ProductionRunStep.order_index, ProductionRunStep.attempt)).all()
    callbacks = db.scalars(select(CallbackEvent).where(CallbackEvent.run_id == run.id)
                          .order_by(CallbackEvent.received_at.desc()).limit(100)).all()
    content = db.get(ContentItem, run.content_id)
    project = db.get(Project, run.project_id)
    stage_rows = [
        {"id": str(s.id), "order_index": s.order_index, "key": s.step_key, "step_key": s.step_key,
         "name": s.step_name or s.step_key, "stage_name": s.step_name or s.step_key,
         "step_type": s.step_type, "status": s.status, "attempt": s.attempt,
         "started_at": s.started_at.isoformat() if s.started_at else None,
         "finished_at": s.finished_at.isoformat() if s.finished_at else None,
         "duration_ms": s.duration_ms, "error": s.error, "output": s.output_data,
         "cost_usd": float(s.cost_usd or 0)}
        for s in steps
    ]
    duration = sum(int(s.duration_ms or 0) for s in steps)
    return {
        "id": str(run.id), "status": run.status, "attempt": run.attempt, "current_step": run.current_step,
        "error": run.error, "trigger_type": run.trigger_type, "template_version": run.template_version,
        "content_id": str(run.content_id), "content_title": content.title if content else None,
        "content_status": content.status if content else None,
        "content_version": run.content_version_id, "template_id": str(run.template_id) if run.template_id else None,
        "n8n_execution_id": run.n8n_execution_id, "n8n_workflow_id": run.n8n_workflow_id,
        "n8n_workflow_name": run.n8n_workflow_name, "n8n_workflow_version": run.n8n_workflow_version,
        "workflow_id": run.n8n_workflow_id, "workflow_name": run.n8n_workflow_name or "Top 5 Review",
        "workflow_version": _version_number(run.n8n_workflow_version),
        "project_id": str(run.project_id), "project_name": project.name if project else None,
        "cost_estimated_usd": float(run.cost_estimated_usd or 0), "cost_actual_usd": float(run.cost_actual_usd or 0),
        "cost_usd": float(run.cost_actual_usd or 0),
        "duration_ms": duration,
        "queued_at": run.queued_at.isoformat() if run.queued_at else None,
        "started_at": run.started_at.isoformat() if run.started_at else None,
        "finished_at": run.finished_at.isoformat() if run.finished_at else None,
        "steps": stage_rows,
        # UI alias; the canonical field remains `steps`.
        "stages": stage_rows,
        "callbacks": [
            {"id": str(c.id), "delivery_id": c.delivery_id, "event": c.event, "signature_valid": c.signature_valid,
             "received_at": c.received_at.isoformat() if c.received_at else None,
             "processed_at": c.processed_at.isoformat() if c.processed_at else None, "error": c.error}
            for c in callbacks
        ],
    }
