"""Webhook and provider endpoint tests (FastAPI routing + persistence, isolated SQLite)."""
from __future__ import annotations

import json
import threading
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

from app.db import get_db
from app.deps import current_user
from app.models import Base, Org, ProviderConnection, User, WebhookEndpoint
from app.routers import providers, webhooks
from app.security import decrypt_secret
from app.services import webhooks as hooksvc


@pytest.fixture()
def api(monkeypatch):
    engine = create_engine(
        "sqlite://",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    Base.metadata.create_all(engine)
    Session = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)
    db = Session()
    org = Org(name="Test Org", slug="test-org")
    db.add(org)
    db.flush()
    user = User(org_id=org.id, email="owner@example.test", password_hash="x", display_name="Owner", global_role="owner")
    db.add(user)
    db.commit()

    app = FastAPI()
    app.include_router(providers.router)
    app.include_router(webhooks.router)

    def override_db():
        session = Session()
        try:
            yield session
        finally:
            session.close()

    app.dependency_overrides[get_db] = override_db
    app.dependency_overrides[current_user] = lambda: user
    client = TestClient(app)
    try:
        yield client, Session, user
    finally:
        client.close()
        db.close()
        engine.dispose()


def test_provider_create_list_and_test(api, monkeypatch):
    client, Session, _user = api

    class FakeResponse:
        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def read(self):
            return json.dumps({"data": [{"id": "model-a"}, {"id": "model-b"}]}).encode()

    seen = {}

    def fake_urlopen(req, timeout=0):
        seen["url"] = req.full_url
        seen["authorization"] = req.headers.get("Authorization")
        return FakeResponse()

    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)

    created = client.post("/api/providers", json={
        "name": "Local LLM",
        "provider": "openai_compatible",
        "base_url": "http://provider.test/v1",
        "api_key": "sk-test-key",
        "default_model": "test-model",
        "is_default": True,
    })
    assert created.status_code == 200, created.text
    connection_id = created.json()["id"]

    with Session() as db:
        row = db.scalar(select(ProviderConnection).where(ProviderConnection.id == uuid.UUID(connection_id)))
        assert row is not None
        assert row.name == "Local LLM"
        assert row.status == "unknown"
        assert row.api_key_ciphertext and "sk-test-key" not in row.api_key_ciphertext
        assert decrypt_secret(row.api_key_ciphertext) == "sk-test-key"

    listed = client.get("/api/providers")
    assert listed.status_code == 200
    items = listed.json()["items"]
    assert [item["name"] for item in items] == ["Local LLM"]
    assert "sk-test-key" not in listed.text

    tested = client.post(f"/api/providers/{connection_id}/test", json={})
    assert tested.status_code == 200, tested.text
    body = tested.json()
    assert body["ok"] is True and body["models"] == 2
    assert seen["url"] == "http://provider.test/v1/models"
    assert seen["authorization"] == "Bearer sk-test-key"

    with Session() as db:
        row = db.scalar(select(ProviderConnection).where(ProviderConnection.id == uuid.UUID(connection_id)))
        assert row.status == "ok"
        assert row.last_tested_at is not None


def test_provider_test_missing_key_and_invalid_id(api):
    client, _Session, _user = api
    created = client.post("/api/providers", json={"name": "No Key", "provider": "local"})
    assert created.status_code == 200, created.text
    tested = client.post(f"/api/providers/{created.json()['id']}/test", json={})
    assert tested.status_code == 400
    assert tested.json()["detail"]["code"] == "missing_api_key"
    invalid = client.post("/api/providers/not-a-uuid/test", json={})
    assert invalid.status_code == 400


class _HookHandler(BaseHTTPRequestHandler):
    received: list[dict] = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length", "0"))
        body = self.rfile.read(length)
        _HookHandler.received.append({"body": body, "headers": dict(self.headers)})
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")


def test_webhook_create_list_and_test_delivery(api, monkeypatch):
    client, Session, _user = api
    _HookHandler.received = []
    server = ThreadingHTTPServer(("127.0.0.1", 0), _HookHandler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    monkeypatch.setenv("AI_STUDIO_WEBHOOK_ALLOW_LOOPBACK", "true")
    try:
        created = client.post("/api/webhooks", json={
            "name": "Render events",
            "url": f"http://127.0.0.1:{port}/hook",
            "events": ["render.completed"],
            "secret": "hook-secret",
        })
        assert created.status_code == 200, created.text
        payload = created.json()
        assert payload["name"] == "Render events"
        endpoint_id = payload["id"]

        listed = client.get("/api/webhooks")
        assert listed.status_code == 200
        items = listed.json()["items"]
        assert len(items) == 1
        assert items[0]["name"] == "Render events"
        assert items[0]["events"] == ["render.completed"]

        with Session() as db:
            row = db.scalar(select(WebhookEndpoint).where(WebhookEndpoint.id == uuid.UUID(endpoint_id)))
            assert row is not None and row.name == "Render events"
            assert "hook-secret" not in row.secret

        tested = client.post(f"/api/webhooks/{endpoint_id}/test", json={})
        assert tested.status_code == 200, tested.text
        result = tested.json()
        assert result["ok"] is True and result["status"] == "delivered"
        assert len(_HookHandler.received) == 1
        delivered = _HookHandler.received[0]
        assert delivered["headers"]["X-AI-Studio-Event"] == "test"
        expected = hooksvc.sign("hook-secret", delivered["body"])
        assert delivered["headers"]["X-AI-Studio-Signature"] == expected
    finally:
        server.shutdown()
        server.server_close()


def test_webhook_name_defaults_from_url_and_rejects_unknown_event(api):
    client, _Session, _user = api
    created = client.post("/api/webhooks", json={
        "url": "https://hooks.example.test/notify",
        "events": ["approval.approved"],
    })
    assert created.status_code == 200, created.text
    assert created.json()["name"] == "hooks.example.test"
    bad = client.post("/api/webhooks", json={"url": "https://hooks.example.test/x", "events": ["nope"]})
    assert bad.status_code == 400
    assert bad.json()["detail"]["code"] == "unknown_event"
