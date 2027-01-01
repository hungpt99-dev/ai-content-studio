"""Integration test for the n8n callback ledger using the disposable test database.

Run inside the app image/container so the app dependencies and DATABASE_URL are available:

    docker exec ai-studio python3 -m pytest tests/test_production_runs_integration.py -q

The test creates a run, stubs the n8n webhook, sends signed callbacks, checks duplicate
delivery handling, and cleans up the run plus any video version it creates.
"""
from __future__ import annotations

import json
import os
import time
import uuid

import pytest

# Point the app at the disposable test database before importing app.db.
os.environ.setdefault("DATABASE_URL", os.environ.get("DATABASE_URL", ""))
os.environ["DATABASE_URL"] = os.environ["DATABASE_URL"].replace("/n8n_content", "/n8n_content_test")
os.environ.setdefault("N8N_CALLBACK_SECRET", "test-callback-secret")
os.environ.setdefault("N8N_WEBHOOK_SECRET", "test-webhook-secret")

from sqlalchemy import select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import ContentItem, ContentVersion, Project, User, VideoVersion  # noqa: E402
from app.services import n8n_runs as nr  # noqa: E402


def _sign(payload: dict, secret: str) -> tuple[bytes, str, str]:
    body = json.dumps(payload, separators=(",", ":"), default=str).encode()
    ts = str(int(time.time()))
    return body, ts, nr.sign_callback(secret, ts, body)


def test_run_callback_flow_and_duplicate_delivery(monkeypatch):
    # Never touch the real n8n webhook in the test.
    posted: dict[str, object] = {}
    def fake_post(url: str, payload: dict, **kwargs):
        posted["url"] = url
        posted["payload"] = payload
        return 200, {"id": "test-exec-1"}
    monkeypatch.setattr(nr, "_post_json", fake_post)
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == "admin@home.arpa"))
        project = db.scalar(select(Project).limit(1))
        content = db.scalar(select(ContentItem).where(ContentItem.project_id == project.id).limit(1))
        if not (user and project and content):
            pytest.skip("seed data not available in test database")

        token = "testtoken-" + uuid.uuid4().hex
        run = nr.create_run(
            db=db, project=project, content=content, user=user, template_id=None,
            topic="integration test", assets=[],
            callback_url=f"http://example.test/api/n8n/callbacks/{token}",
            callback_token=token,
        )
        assert run.status == "running", run.error
        assert str(project.id) == posted.get("payload", {}).get("project_id"), posted.get("payload")
        secret = nr.N8N_CALLBACK_SECRET
        assert secret
        prefix = uuid.uuid4().hex[:8]
        def d(n: int) -> str:
            return f"{prefix}-d{n}"

        def cb(event: str, delivery: str, **extra):
            payload = {
                "event": event, "run_id": str(run.id), "attempt": 1,
                "delivery_id": delivery, **extra,
            }
            body, ts, sig = _sign(payload, secret)
            assert nr.verify_callback(secret, ts, sig, body)
            ok, message = nr.apply_callback(db, run, payload, delivery_id=delivery,
                                           signature_valid=True)
            assert ok is False, message
            return message

        cb("run.started", d(0), n8n_execution_id="test-exec-1")
        cb("step.started", d(1), step_key="analyze", order_index=0, status="running")
        cb("step.completed", d(2), step_key="analyze", order_index=0, status="succeeded",
           output={"detected_shots": 5})
        cb("step.started", d(2.5), step_key="script", order_index=2, status="running")
        cb("step.completed", d(2.6), step_key="script", order_index=2, status="succeeded",
           output={"script": {"hook": "Generated hook", "scenes": [
               {"id": "s1", "dur": 8, "narration": "Generated narration.", "subtitle": "Generated subtitle"}]}})
        cb("step.started", d(2.7), step_key="assets", order_index=3, status="running")
        cb("step.completed", d(2.8), step_key="assets", order_index=3, status="succeeded",
           output={"assets": [{"id": "asset_0", "kind": "image"}]})
        cb("step.started", d(2.9), step_key="storyboard", order_index=4, status="running")
        cb("step.completed", d(3), step_key="storyboard", order_index=4, status="succeeded",
           output={"storyboard": {"scenes": [
               {"id": "s1", "dur": 8, "narration": "Generated narration.", "subtitle": "Generated subtitle"}]}})
        cb("step.started", d(3.1), step_key="tts", order_index=5, status="running")
        cb("step.completed", d(3.2), step_key="tts", order_index=5, status="succeeded",
           output={"audio_path": None, "tts_status": "no_tts_engine",
                   "storyboard": {"scenes": [{"id": "s1", "dur": 8}]},
                   "script": {"scenes": [{"id": "s1", "dur": 8}]},
                   "assets": [{"id": "asset_0"}]})
        cb("step.started", d(3.3), step_key="render", order_index=6, status="running")
        cb("step.completed", d(4), step_key="render", order_index=6, status="succeeded",
           output={
               "video_path": "/opt/top5-render/renders/58eaf6d4-8db1-45d6-9264-eeb8e54e6a42-1798597449368/video.mp4",
               "width": 1080, "height": 1920, "duration_seconds": 80.0,
               "qc_pass": True, "render_hash": "deadbeef",
           })
        cb("approval.requested", d(5), step_key="approval", order_index=8, status="waiting")
        cb("approval.resolved", d(6), step_key="approval", order_index=8, status="running",
           decision="approved")
        cb("publish.requested", d(7), step_key="publish", order_index=9, status="blocked")

        # Same delivery id must be a no-op and return duplicate=true.
        payload = {"event": "run.started", "run_id": str(run.id), "attempt": 1,
                  "delivery_id": d(0), "n8n_execution_id": "test-exec-1"}
        body, ts, sig = _sign(payload, secret)
        ok, message = nr.apply_callback(db, run, payload, delivery_id=d(0),
                                      signature_valid=nr.verify_callback(secret, ts, sig, body))
        assert ok is True
        assert message == "duplicate_delivery"

        db.expire_all()
        run2 = db.get(type(run), run.id)
        assert run2.status == "blocked"
        assert run2.n8n_execution_id == "test-exec-1"
        from app.models_runs import ProductionRunStep
        step_keys = [s.step_key for s in db.scalars(select(ProductionRunStep).where(ProductionRunStep.run_id == run.id).order_by(ProductionRunStep.order_index))]
        assert step_keys[:7] == ["analyze", "research", "script", "assets", "storyboard", "tts", "render"]
        assert db.scalar(select(ProductionRunStep).where(ProductionRunStep.run_id == run.id,
                                                        ProductionRunStep.step_key == "render")).status == "succeeded"

        # The render callback created a new content/video version.
        versions = db.scalars(select(VideoVersion).where(VideoVersion.content_id == content.id).order_by(VideoVersion.version)).all()
        assert versions, "expected a video version"
        assert content.current_version == versions[-1].version
        cv = db.scalar(select(ContentVersion).where(ContentVersion.content_id == content.id)
                      .order_by(ContentVersion.version.desc()).limit(1))
        assert cv is not None
        assert cv.script.get("hook") == "Generated hook", cv.script
        assert cv.storyboard.get("scenes"), cv.storyboard
        assert cv.assets, cv.assets

        # Clean up the run cascade; leave the test DB otherwise disposable.
        db.delete(run2)
        db.commit()
    finally:
        db.close()
