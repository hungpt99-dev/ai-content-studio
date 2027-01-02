"""Outbound webhooks with HMAC signing, retries, and an SSRF guard."""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import socket
import uuid
from typing import Any
from urllib.parse import urlparse

import httpx
from sqlalchemy import select

from ..models import WebhookDelivery, WebhookEndpoint, utcnow
from ..security import decrypt_secret


def _blocked_host(host: str | None) -> bool:
    if not host:
        return True
    try:
        infos = socket.getaddrinfo(host, None)
    except socket.gaierror:
        return True
    for info in infos:
        try:
            addr = __import__("ipaddress").ip_address(info[4][0])
        except ValueError:
            return True
        if addr.is_loopback:
            if os.environ.get("AI_STUDIO_WEBHOOK_ALLOW_LOOPBACK") == "true":
                continue
            return True
        if addr.is_link_local or addr.is_multicast or addr.is_reserved or addr.is_unspecified:
            return True
        if addr.is_private and os.environ.get("AI_STUDIO_ALLOW_PRIVATE_WEBHOOKS") != "true":
            return True
    return False


def sign(secret: str, body: bytes) -> str:
    return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()


def emit_event(db, org_id: uuid.UUID, event: str, payload: dict[str, Any], max_attempts: int = 5) -> int:
    """Persist deliveries for active endpoints and enqueue them immediately."""
    endpoints = db.scalars(select(WebhookEndpoint).where(
        WebhookEndpoint.org_id == org_id, WebhookEndpoint.is_active.is_(True)
    )).all()
    created: list[WebhookDelivery] = []
    for endpoint in endpoints:
        delivery = WebhookDelivery(endpoint_id=endpoint.id, event=event, payload=payload,
                                  status="pending", attempts=0)
        db.add(delivery)
        created.append(delivery)
    db.commit()
    for delivery in created:
        _deliver(db, delivery, max_attempts)
    return len(created)


def _deliver(db, delivery: WebhookDelivery, max_attempts: int) -> None:
    endpoint = db.get(WebhookEndpoint, delivery.endpoint_id)
    if endpoint is None or _blocked_host(urlparse(endpoint.url).hostname):
        delivery.status = "failed"
        delivery.last_error = "blocked or endpoint missing"
        db.commit()
        return
    body = json.dumps(delivery.payload, sort_keys=True).encode()
    try:
        signing_secret = decrypt_secret(endpoint.secret)
    except Exception:
        signing_secret = endpoint.secret
    headers = {"X-AI-Studio-Event": delivery.event,
              "X-AI-Studio-Delivery": str(delivery.id),
              "X-AI-Studio-Signature": sign(signing_secret, body)}
    delivery.attempts = (delivery.attempts or 0) + 1
    try:
        import httpx

        with httpx.Client(timeout=10) as client:
            r = client.post(endpoint.url, content=body, headers=headers)
        if r.status_code < 300:
            delivery.status = "delivered"
            delivery.delivered_at = utcnow()
            delivery.last_error = None
        else:
            delivery.status = "failed"
            delivery.last_error = f"HTTP {r.status_code}: {r.text[:500]}"
            if delivery.attempts >= max_attempts:
                db.commit()
                return
    except Exception as exc:  # noqa: BLE001
        delivery.status = "failed"
        delivery.last_error = str(exc)[:500]
        if delivery.attempts >= max_attempts:
            db.commit()
            return
    db.commit()