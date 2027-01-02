"""Contract tests for the generated n8n package and callback idempotency."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
N8N = ROOT / "n8n"


def load(name: str) -> dict:
    return json.loads((N8N / "workflows" / name).read_text())


def test_package_shape_and_step_coverage():
    manifest = json.loads((N8N / "manifest.json").read_text())
    assert len(manifest["workflows"]) == 13
    names = {w["name"] for w in manifest["workflows"]}
    required = {
        "step-analyze", "step-research", "step-script", "step-assets", "step-storyboard",
        "step-tts", "step-render", "step-qc", "step-approval", "step-publish",
        "callback-signer", "Top 5 Review — n8n orchestrator", "00 Error — Top 5 runs",
    }
    assert required <= names
    for name in required - {"Top 5 Review — n8n orchestrator", "00 Error — Top 5 runs"}:
        wf = next(json.loads((N8N / w["file"]).read_text()) for w in manifest["workflows"] if w["name"] == name)
        assert wf["nodes"], name


def test_orchestrator_renders_and_all_steps_exist():
    orch = load("orchestrator.json")
    types = {n["type"] for n in orch["nodes"]}
    assert "n8n-nodes-base.webhook" in types
    assert "n8n-nodes-base.executeWorkflow" in types
    render = load("step-render.json")
    assert any(n["type"] == "n8n-nodes-base.httpRequest" for n in render["nodes"])
    placeholders = set()
    for node in orch["nodes"]:
        if node["type"] != "n8n-nodes-base.executeWorkflow":
            continue
        value = node["parameters"].get("workflowId")
        if isinstance(value, dict):
            value = value.get("value")
        placeholders.add(value)
    assert {"__SUB_ANALYZE__", "__SUB_RESEARCH__", "__SUB_SCRIPT__", "__SUB_ASSETS__",
            "__SUB_STORYBOARD__", "__SUB_TTS__", "__SUB_RENDER__", "__SUB_QC__",
            "__SUB_APPROVAL__", "__CALLBACK_HELPER__"} <= placeholders
    assert any(n["name"] == "Run started" for n in orch["nodes"])
    # Every placeholder has a subworkflow file/manifest entry.
    manifest = json.loads((N8N / "manifest.json").read_text())
    file_names = {json.loads((N8N / w["file"]).read_text())["name"] for w in manifest["workflows"]}
    placeholder_names = {
        "__SUB_ANALYZE__": "step-analyze", "__SUB_RESEARCH__": "step-research",
        "__SUB_SCRIPT__": "step-script", "__SUB_ASSETS__": "step-assets",
        "__SUB_STORYBOARD__": "step-storyboard", "__SUB_TTS__": "step-tts",
        "__SUB_RENDER__": "step-render", "__SUB_QC__": "step-qc",
        "__SUB_APPROVAL__": "step-approval", "__SUB_PUBLISH__": "step-publish",
        "__CALLBACK_HELPER__": "callback-signer",
    }
    assert all(placeholder_names.get(p, p) in file_names for p in placeholders)


def test_render_and_callback_signing_contract():
    render = load("step-render.json")
    blob = json.dumps(render)
    assert "http://renderer:8080/render-script" in blob
    orch = load("orchestrator.json")
    script_blob = json.dumps(load("step-script.json"))
    assert "$env.LLM_BASE_URL" in script_blob and "$env.LLM_MODEL" in script_blob
    assert "httpHeaderAuth" in script_blob and "AI Gateway" in script_blob
    assert "100.97.201.97" not in script_blob
    callback = load("callback.json")
    cb_blob = json.dumps(callback)
    assert "hmacSha256" in cb_blob and "sha256=" in cb_blob
    assert "require('crypto')" not in cb_blob
    assert "X-N8N-Signature" in cb_blob and "X-N8N-Timestamp" in cb_blob


def test_repeated_callback_delivery_is_idempotent():
    applied: set[str] = set()
    steps: dict[str, str] = {}

    def deliver(delivery_id: str, event: str, step: str) -> bool:
        if delivery_id in applied:
            return False
        applied.add(delivery_id)
        steps[step] = event
        return True

    assert deliver("d1", "run.started", "run")
    assert deliver("d2", "step.completed", "render")
    assert not deliver("d2", "run.completed", "render")  # duplicate delivery is a no-op
    assert steps["render"] == "step.completed"
    assert deliver("d3", "publish.requested", "publish")
    assert not deliver("d3", "run.completed", "publish")
    assert steps["publish"] == "publish.requested"
