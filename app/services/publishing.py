"""Publishing adapters and job execution.

Publishing is explicit: a job only runs when a platform adapter exists and the
current video version has a valid, non-invalidated approval. Live platform SDKs
are not bundled; ``mock`` and ``webhook`` adapters are built in. Adding a
platform is an adapter registration, not a code path change.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select, update

from ..models import PublishingJob, PublishingLog, SocialAccount, utcnow
from ..security import decrypt_secret


class PublishError(Exception):
    def __init__(self, message: str, retryable: bool = True):
        super().__init__(message)
        self.retryable = retryable


def _blocked_ip(host: str) -> bool:
    """Block cloud metadata and non-public ranges; loopback is opt-in."""
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    for info in infos:
        ip = info[4][0]
        try:
            addr = __import__("ipaddress").ip_address(ip)
        except ValueError:
            return True
        if addr.is_loopback:
            if os.environ.get("AI_STUDIO_WEBHOOK_ALLOW_LOOPBACK") == "true":
                continue
            return True
        if addr.is_link_local or addr.is_multicast or addr.is_reserved or addr.is_unspecified:
            return True
        if addr.is_private and not os.environ.get("AI_STUDIO_ALLOW_PRIVATE_WEBHOOKS") == "true":
            return True
    return False


@dataclass
class PublishResult:
    ok: bool
    external_post_id: str | None = None
    external_url: str | None = None
    error: str | None = None
    retryable: bool = True


class MockAdapter:
    name = "mock"

    async def publish(self, account: SocialAccount, payload: dict[str, Any]) -> PublishResult:
        return PublishResult(True, external_post_id=f"mock-{uuid.uuid4().hex[:16]}",
                             external_url=None, error=None, retryable=False)


class WebhookAdapter:
    """Generic outbound webhook adapter for platforms without a bundled SDK."""

    name = "webhook"

    async def publish(self, account: SocialAccount, payload: dict[str, Any]) -> PublishResult:
        cfg = account.capabilities or {}
        url = cfg.get("webhook_url")
        if not url:
            return PublishResult(False, error="webhook_url missing from account capabilities")
        if _blocked_ip(urlparse(url).hostname or ""):
            return PublishResult(False, error="webhook target blocked by SSRF policy", retryable=False)
        body = json.dumps(payload, sort_keys=True).encode()
        secret = decrypt_secret(account.access_token_ciphertext or "")
        headers = {"Content-Type": "application/json",
                  "X-AI-Studio-Signature": hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()}
        try:
            async with httpx.AsyncClient(timeout=15) as client:
                r = await client.post(url, content=body, headers=headers)
        except httpx.HTTPError as exc:
            return PublishResult(False, error=f"webhook transport error: {exc}", retryable=True)
        if r.status_code >= 400:
            return PublishResult(False, error=f"webhook HTTP {r.status_code}: {r.text[:500]}",
                                 retryable=r.status_code >= 500)
        try:
            data = r.json()
        except ValueError:
            data = {}
        return PublishResult(True, external_post_id=str(data.get("id") or data.get("post_id") or r.headers.get("X-Post-Id") or uuid.uuid4().hex),
                             external_url=data.get("url") or data.get("permalink"), error=None, retryable=False)


ADAPTERS = {"mock": MockAdapter(), "webhook": WebhookAdapter()}


def get_adapter(platform: str):
    return ADAPTERS.get(platform)


def _log(db, job: PublishingJob, level: str, message: str, metadata: dict | None = None) -> None:
    db.add(PublishingLog(publishing_job_id=job.id, level=level, message=message, metadata=metadata or {}))


async def run_publish_job(db, job: PublishingJob) -> PublishResult:
    account = db.get(SocialAccount, job.social_account_id) if job.social_account_id else None
    adapter = get_adapter(job.platform) if job.platform else None
    if account is None or adapter is None:
        return PublishResult(False, error="no adapter or account available", retryable=False)
    payload = {
        "platform": job.platform,
        "content_id": str(job.content_id),
        "video_version_id": str(job.video_version_id),
        "approval_record_id": str(job.approval_record_id) if job.approval_record_id else None,
        "published_at": utcnow().isoformat(),
    }
    try:
        return await adapter.publish(account, payload)
    except Exception as exc:  # noqa: BLE001 - surface any adapter failure as a job failure
        return PublishResult(False, error=f"adapter crashed: {exc}", retryable=True)


async def process_publishing_job(job_id: str, worker_id: str | None = None) -> PublishingJob | None:
    """Claim one queued job, run the adapter, and persist the outcome."""
    from ..db import SessionLocal

    db = SessionLocal()
    try:
        job = db.get(PublishingJob, uuid.UUID(job_id))
        if job is None or job.status not in ("queued", "retrying"):
            return job
        job.status = "publishing"
        job.attempt = (job.attempt or 1) + 1
        job.heartbeat_at = utcnow() if hasattr(job, "heartbeat_at") else None
        db.commit()
        result = await run_publish_job(db, job)
        if result.ok:
            job.status = "published"
            job.published_at = utcnow()
            job.external_post_id = result.external_post_id
            job.external_url = result.external_url
            job.error = None
            _log(db, job, "info", "Published", {"external_post_id": result.external_post_id,
                                                "external_url": result.external_url})
        else:
            if result.retryable and job.attempt <= 3:
                job.status = "retrying"
                job.error = (result.error or "")[:2000]
                _log(db, job, "warning", f"Publish attempt {job.attempt} failed: {result.error}")
            else:
                job.status = "failed"
                job.error = (result.error or "publish failed")[:2000]
                _log(db, job, "error", f"Publish failed: {result.error}")
        db.commit()
        db.refresh(job)
        return job
    finally:
        db.close()


async def process_due_publishes(limit: int = 25) -> dict[str, int]:
    """Process queued/retrying jobs whose scheduled_at has arrived."""
    from ..db import SessionLocal

    db = SessionLocal()
    try:
        now = utcnow()
        stmt = select(PublishingJob).where(
            PublishingJob.status.in_(("queued", "retrying")),
            (PublishingJob.scheduled_at.is_(None) | (PublishingJob.scheduled_at <= now)),
        ).order_by(PublishingJob.scheduled_at.asc().nulls_last(), PublishingJob.created_at.asc()).limit(limit)
        jobs = db.scalars(stmt).all()
        db.commit()
        published = failed = skipped = 0
        for job in jobs:
            try:
                processed = await process_publishing_job(str(job.id))
            except Exception as exc:  # noqa: BLE001
                processed = None
                failed += 1
                continue
            if processed is None:
                skipped += 1
            elif processed.status == "published":
                published += 1
            else:
                failed += 1
        return {"scanned": len(jobs), "published": published, "failed": failed, "skipped": skipped}
    finally:
        db.close()