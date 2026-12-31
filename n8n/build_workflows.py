#!/usr/bin/env python3
"""Generate the Top 5 n8n workflow package (JSON only; does not import or activate).

The package is deliberately split:
  orchestrator.json  -- webhook, step orchestration, render, QC/approval/publish flow
  step-*.json        -- one subworkflow per production step
  callback.json      -- signed Studio callback helper
  error.json         -- error workflow (stops runs from staying "running" forever)

The orchestrator uses a demo fast path by default (the built-in Top 5 renderer). Set
N8N_DEMO_FAST_PATH=false in n8n to use the full template-driven path; the full path
requires n8n AI credentials and the Studio style-template API.
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "workflows"
OUT.mkdir(exist_ok=True)

N8N = "http://ai-studio:8000"
RENDER = "http://100.97.201.97:8788/render"
CALLBACK_HELPER = "__CALLBACK_HELPER__"
ERROR_WORKFLOW = "__ERROR_WORKFLOW__"


def node(name: str, typ: str, params: dict, pos: list[int], type_version: float | int = 1,
         webhook_id: str | None = None, credentials: dict | None = None) -> dict:
    n = {
        "name": name,
        "type": typ,
        "typeVersion": type_version,
        "position": pos,
        "parameters": params,
        "id": str(abs(hash((name, typ))) % (10**20)),
    }
    if webhook_id:
        n["webhookId"] = webhook_id
    if credentials:
        n["credentials"] = credentials
    return n


def set_node(name: str, values: dict[str, str], pos: list[int]) -> dict:
    assignments = [{"id": f"a{i}", "name": k, "value": v, "type": "string"} for i, (k, v) in enumerate(values.items())]
    return node(name, "n8n-nodes-base.set", {"assignments": {"assignments": assignments}, "options": {}}, pos, 3.4)


def http_node(name: str, url_expr: str, method: str = "POST", pos: list[int] = [0, 0],
              body_expr: str | None = None, headers: dict | None = None,
              credential: str | None = None, response: str = "json") -> dict:
    params: dict = {
        "method": method,
        "url": url_expr,
        "authentication": "genericCredentialType" if credential else "none",
        "options": {"timeout": 300000},
    }
    if credential:
        params["genericAuthType"] = "httpHeaderAuth"
        params["httpHeaderAuth"] = {"name": credential}
    if body_expr is not None:
        params["sendBody"] = True
        params["specifyBody"] = "json"
        params["jsonBody"] = body_expr
    if headers:
        params["headers"] = {"headers": [{"name": k, "value": v} for k, v in headers.items()]}
    if response != "json":
        params["options"] = {"response": {"responseFormat": response}}
    return node(name, "n8n-nodes-base.httpRequest", params, pos, 4.2)


def execute_node(name: str, placeholder: str, pos: list[int], input_expr: str = "{{ $json }}",
                 output: str = "first") -> dict:
    return node(
        name,
        "n8n-nodes-base.executeWorkflow",
        {
            "workflowId": placeholder,
            "workflowName": "",
            "resolveFixedData": False,
            "outputData": output,
            "options": {},
        },
        pos,
        4.2,
    )


def code_node(name: str, js: str, pos: list[int]) -> dict:
    return node(name, "n8n-nodes-base.code", {"jsCode": js, "mode": "runOnceForAllItems"}, pos, 2)


def connect(connections: dict, source: str, target: str, source_index: int = 0, target_index: int = 0) -> None:
    connections.setdefault(source, {"main": [[], [] ]})
    while len(connections[source]["main"]) <= source_index:
        connections[source]["main"].append([])
    connections[source]["main"][source_index].append({"node": target, "type": "main", "index": target_index})


def workflow(name: str, nodes: list[dict], connections: dict, active: bool = False,
             settings: dict | None = None) -> dict:
    return {
        "name": name,
        "nodes": nodes,
        "connections": connections,
        "settings": settings or {"saveExecutionProgress": True, "saveManualExecutions": True,
                                "callerPolicy": "workflowsFromOwner"},
        "staticData": {},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": True},
        "tags": [],
        "active": active,
        "versionId": "1",
        "id": "",
        "isArchived": False,
    }


def subworkflow(name: str, code_js: str, pos: list[int] = [0, 0]) -> dict:
    """A subworkflow with a manual trigger and one code node; called by the orchestrator."""
    nodes = [
        node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
        node("Normalize", "n8n-nodes-base.code", {"jsCode": code_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
    ]
    connections = {"Start": {"main": [[{"node": "Normalize", "type": "main", "index": 0}]]}}
    return workflow(name, nodes, connections)


def callback_subworkflow() -> dict:
    code = r"""
const crypto = require('crypto');
const secret = $env.N8N_CALLBACK_SECRET || '';
const token = $env.N8N_WEBHOOK_SECRET || '';
const body = JSON.stringify($json.payload || {});
const ts = Math.floor(Date.now() / 1000).toString();
const signature = 'sha256=' + crypto.createHmac('sha256', secret).update(ts + '.' + body).digest('hex');
return [{ json: {
  body,
  headers: {
    'X-Studio-Token': token,
    'X-N8N-Timestamp': ts,
    'X-N8N-Signature': signature,
    'Content-Type': 'application/json',
  },
}}];
"""
    http = http_node("POST callback", "{{ $json.callback_url }}", "POST", [460, 0], headers=None)
    # The HTTP node must send the raw signed body and headers from the Code node.
    http["parameters"]["sendBody"] = True
    http["parameters"]["specifyBody"] = "raw"
    http["parameters"]["raw"] = "={{ $json.body }}"
    http["parameters"]["headers"] = {"headers": [
        {"name": "X-Studio-Token", "value": "={{ $json.headers['X-Studio-Token'] }}"},
        {"name": "X-N8N-Timestamp", "value": "={{ $json.headers['X-N8N-Timestamp'] }}"},
        {"name": "X-N8N-Signature", "value": "={{ $json.headers['X-N8N-Signature'] }}"},
    ]}
    http["parameters"]["options"] = {"timeout": 30000, "response": {"responseFormat": "json"}}
    nodes = [
        node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
        code_node("Sign", code, [240, 0]),
        http,
    ]
    connections = {"Start": {"main": [[{"node": "Sign", "type": "main", "index": 0}]]},
                   "Sign": {"main": [[{"node": "POST callback", "type": "main", "index": 0}]]}}
    return workflow("callback-signer", nodes, connections)


def step_subworkflow(name: str, title: str, js: str) -> dict:
    return subworkflow(f"step-{name}", js)


def main() -> None:
    # Subworkflows: one per required step. The full path uses them; the demo fast path
    # skips analysis/script/TTS and goes straight to the real renderer.
    analyze_js = r"""
const t = $json.template_id || $json.templateId || null;
if (!t) return [{ json: { ok: false, error_code: 'template_required', message: 'A style template id is required for analysis.' } }];
const spec = await $http.request({ method: 'GET', url: `http://ai-studio:8000/api/style-templates/${t}/spec` });
const shots = await $http.request({ method: 'GET', url: `http://ai-studio:8000/api/style-templates/${t}/shots` });
return [{ json: { ok: true, template_id: t, spec: spec.spec || spec, shots: shots.items || [], unknowns: (spec.spec?.unknowns || []) } }];
"""
    research_js = r"""
const content = await $http.request({ method: 'GET', url: `http://ai-studio:8000/api/content/${$json.content_id}` });
return [{ json: { ok: true, content: content, notes: [] } }];
"""
    script_js = r"""
// The full path needs an n8n AI credential for script generation. Return a clear
// missing-provider failure instead of inventing copy or silently skipping the step.
return [{ json: { ok: false, error_code: 'provider_missing',
  message: 'Script generation requires an n8n AI credential; Studio does not call AI providers.' } }];
"""
    assets_js = r"""
return [{ json: { ok: false, error_code: 'asset_generation_unsupported',
  message: 'AI image/video asset generation is not configured in this build.' } }];
"""
    storyboard_js = r"""
const script = $json.script || {};
return [{ json: { ok: true, shots: (script.shots || []).map((s, i) => ({ index: i, ...s })), notes: [] } }];
"""
    tts_js = r"""
return [{ json: { ok: false, error_code: 'tts_provider_missing',
  message: 'TTS requires an n8n TTS credential; no voice is hardcoded.' } }];
"""
    qc_js = r"""
const out = $json.render_output || {};
const failures = [];
if (!out.video_path) failures.push('missing video_path');
if (out.qc_pass === false) failures.push('renderer qc_pass=false');
return [{ json: { ok: failures.length === 0, failures, render_output: out } }];
"""
    approval_js = r"""
const payload = {
  event: 'approval.requested',
  run_id: $json.run_id,
  attempt: $json.attempt,
  step_key: 'approval',
  order_index: 8,
  status: 'waiting',
  step_name: 'Approval',
  output: { template_id: $json.template_id, content_id: $json.content_id },
};
return [{ json: { event: 'approval.requested', payload, callback_url: $json.callback_url } }];
"""
    publish_js = r"""
const payload = {
  event: 'publish.requested',
  run_id: $json.run_id,
  attempt: $json.attempt,
  step_key: 'publish',
  order_index: 9,
  status: 'blocked',
  step_name: 'Publish',
  error: 'Publishing is disabled; no social adapter is configured.',
};
return [{ json: { event: 'publish.requested', payload, callback_url: $json.callback_url } }];
"""
    render_js = r"""
return [{ json: { ok: true, render_output: $json.render_output || {} } }];
"""
    files = {
        "step-analyze.json": workflow("step-analyze", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Fetch spec", "n8n-nodes-base.httpRequest", {
                "method": "GET", "url": "={{ `http://ai-studio:8000/api/style-templates/` + $json.template_id + `/spec` }}",
                "authentication": "none", "options": {"timeout": 30000},
            }, [220, 0], 4.2),
            node("Fetch shots", "n8n-nodes-base.httpRequest", {
                "method": "GET", "url": "={{ `http://ai-studio:8000/api/style-templates/` + $json.template_id + `/shots` }}",
                "authentication": "none", "options": {"timeout": 30000},
            }, [440, 0], 4.2),
            node("Return", "n8n-nodes-base.code", {"jsCode": analyze_js, "mode": "runOnceForAllItems"}, [660, 0], 2),
        ], {
            "Start": {"main": [[{"node": "Fetch spec", "type": "main", "index": 0}]]},
            "Fetch spec": {"main": [[{"node": "Fetch shots", "type": "main", "index": 0}]]},
            "Fetch shots": {"main": [[{"node": "Return", "type": "main", "index": 0}]]},
        }),
        "step-research.json": workflow("step-research", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Load content", "n8n-nodes-base.httpRequest", {
                "method": "GET", "url": "={{ `http://ai-studio:8000/api/content/` + $json.content_id }}",
                "authentication": "none", "options": {"timeout": 30000},
            }, [220, 0], 4.2),
            node("Return", "n8n-nodes-base.code", {"jsCode": research_js, "mode": "runOnceForAllItems"}, [440, 0], 2),
        ], {
            "Start": {"main": [[{"node": "Load content", "type": "main", "index": 0}]]},
            "Load content": {"main": [[{"node": "Return", "type": "main", "index": 0}]]},
        }),
        "step-script.json": workflow("step-script", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": script_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-assets.json": workflow("step-assets", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": assets_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-storyboard.json": workflow("step-storyboard", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": storyboard_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-tts.json": workflow("step-tts", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": tts_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-render.json": workflow("step-render", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Render", "n8n-nodes-base.httpRequest", {
                "method": "POST", "url": RENDER,
                "authentication": "genericCredentialType", "genericAuthType": "httpHeaderAuth",
                "httpHeaderAuth": {"name": "Top5 Render"},
                "sendBody": True, "specifyBody": "json",
                "jsonBody": "={{ JSON.stringify({ content_id: $json.content_id, template_id: $json.template_id, topic: $json.topic }) }}",
                "options": {"timeout": 900000},
            }, [220, 0], 4.2),
            node("Return", "n8n-nodes-base.code", {"jsCode": render_js, "mode": "runOnceForAllItems"}, [440, 0], 2),
        ], {
            "Start": {"main": [[{"node": "Render", "type": "main", "index": 0}]]},
            "Render": {"main": [[{"node": "Return", "type": "main", "index": 0}]]},
        }),
        "step-qc.json": workflow("step-qc", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": qc_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-approval.json": workflow("step-approval", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": approval_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-publish.json": workflow("step-publish", [
            node("Start", "n8n-nodes-base.manualTrigger", {}, [0, 0], 1),
            node("Return", "n8n-nodes-base.code", {"jsCode": publish_js, "mode": "runOnceForAllItems"}, [220, 0], 2),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
    }
    # Write the step subworkflows and callback helper first.
    for fname, wf in files.items():
        (OUT / fname).write_text(json.dumps(wf, indent=2) + "\n")
    (OUT / "callback.json").write_text(json.dumps(callback_subworkflow(), indent=2) + "\n")

    # Orchestrator: webhook -> input -> demo/full path -> render -> QC -> approval ->
    # wait-for-approval -> publish -> terminal callback. All callbacks are signed by the
    # callback-signer subworkflow. The demo fast path is on by default.
    nodes: list[dict] = []
    connections: dict = {}
    nodes.append(node("Webhook", "n8n-nodes-base.webhook", {
        "httpMethod": "POST", "path": "pipeline-run", "responseMode": "responseNode", "options": {},
    }, [-420, 0], 2, webhook_id="pipeline-run"))
    nodes.append(set_node("Input", {
        "run_id": "={{ $json.body.run_id || $json.run_id || '' }}",
        "attempt": "={{ $json.body.attempt || 1 }}",
        "content_id": "={{ $json.body.content_id || $json.content_id || '' }}",
        "template_id": "={{ $json.body.template_id || '' }}",
        "template_version": "={{ $json.body.template_version || '1.0.0' }}",
        "topic": "={{ $json.body.topic || 'Top 5' }}",
        "assets": "={{ $json.body.assets || [] }}",
        "callback_url": "={{ $json.body.callback_url || '' }}",
        "idempotency_key": "={{ $json.body.idempotency_key || '' }}",
    }, [-200, 0]))
    nodes.append(node("Demo fast path", "n8n-nodes-base.if", {
        "conditions": {"options": {"caseSensitive": True, "typeVersion": 2, "conditions": [
            {"id": "c1", "leftValue": "={{ $env.N8N_DEMO_FAST_PATH !== 'false' }}", "rightValue": True,
             "operator": {"type": "boolean", "operation": "true"},
             "singleValue": True}
        ]}, "combinator": "and"}, "options": {}
    }, [20, 0], 2))
    # Full path branches (kept for the architecture; requires n8n AI credentials).
    nodes.append(execute_node("Full analyze", "__SUB_ANALYZE__", [240, -200]))
    nodes.append(execute_node("Full research", "__SUB_RESEARCH__", [460, -200]))
    nodes.append(execute_node("Full script", "__SUB_SCRIPT__", [680, -200]))
    nodes.append(execute_node("Full assets", "__SUB_ASSETS__", [900, -200]))
    nodes.append(execute_node("Full storyboard", "__SUB_STORYBOARD__", [1120, -200]))
    nodes.append(execute_node("Full tts", "__SUB_TTS__", [1340, -200]))
    # Demo path + full path converge on the render step.
    nodes.append(execute_node("Render", "__SUB_RENDER__", [240, 120]))
    nodes.append(execute_node("QC", "__SUB_QC__", [460, 120]))
    nodes.append(execute_node("Approval", "__SUB_APPROVAL__", [680, 120]))
    nodes.append(node("Wait for approval", "n8n-nodes-base.wait", {
        "resume": "webhook", "webhookId": "approval-resume", "options": {},
    }, [900, 120], 1.1))
    nodes.append(execute_node("Publish", "__SUB_PUBLISH__", [1120, 120]))
    nodes.append(code_node("Terminal", r"""
const base = $json.event || 'publish.requested';
const payload = { ...($json.payload || {}), event: base, run_id: $json.run_id, attempt: $json.attempt,
  step_key: base === 'publish.requested' || base === 'run.completed' ? 'publish' : 'error' };
return [{ json: { event: base, payload, callback_url: $json.callback_url } }];
""", [1340, 120]))
    # The terminal node calls the callback helper (registered as a subworkflow by the
    # import script); the actual HTTP POST is in callback.json.
    nodes.append(execute_node("Callback", CALLBACK_HELPER, [1560, 120], "{{ $json }}"))
    nodes.append(node("Respond", "n8n-nodes-base.respondToWebhook", {
        "respondWith": "json",
        "responseBody": "={{ JSON.stringify({ ok: true, run_id: $json.run_id, status: $json.status || 'awaiting_approval' }) }}",
        "options": {},
    }, [1780, 120], 1.1))

    connect(connections, "Webhook", "Input")
    connect(connections, "Input", "Demo fast path")
    connect(connections, "Demo fast path", "Full analyze", 0, 0)
    connect(connections, "Full analyze", "Full research", 0, 0)
    connect(connections, "Full research", "Full script", 0, 0)
    connect(connections, "Full script", "Full assets", 0, 0)
    connect(connections, "Full assets", "Full storyboard", 0, 0)
    connect(connections, "Full storyboard", "Full tts", 0, 0)
    connect(connections, "Full tts", "Render", 0, 0)
    connect(connections, "Demo fast path", "Render", 1, 0)
    connect(connections, "Render", "QC", 0, 0)
    connect(connections, "QC", "Approval", 0, 0)
    connect(connections, "Approval", "Wait for approval", 0, 0)
    connect(connections, "Wait for approval", "Publish", 0, 0)
    connect(connections, "Publish", "Terminal", 0, 0)
    connect(connections, "Terminal", "Callback", 0, 0)
    connect(connections, "Callback", "Respond", 0, 0)

    orchestrator = workflow("Top 5 Review — n8n orchestrator", nodes, connections,
                            settings={"saveExecutionProgress": True, "saveManualExecutions": True,
                                      "callerPolicy": "workflowsFromOwner"})
    (OUT / "orchestrator.json").write_text(json.dumps(orchestrator, indent=2) + "\n")

    # Error workflow: record the failure, callback run.failed, and stop. It is imported
    # but not activated automatically; the import script requires an explicit --apply.
    error_nodes = [
        node("Error trigger", "n8n-nodes-base.errorTrigger", {}, [0, 0], 1),
        code_node("Record failure", r"""
return [{ json: {
  event: 'run.failed',
  run_id: $json.run_id || $json.execution?.workflowData?.[0]?.run_id || '',
  attempt: 1,
  step_key: 'error',
  status: 'failed',
  error: $json.error?.message || 'Workflow error',
  callback_url: $json.callback_url || '',
}}];
""", [240, 0]),
        execute_node("Callback", CALLBACK_HELPER, [460, 0], "{{ $json }}"),
    ]
    error = workflow("00 Error — Top 5 runs", error_nodes, {
        "Error trigger": {"main": [[{"node": "Record failure", "type": "main", "index": 0}]]},
        "Record failure": {"main": [[{"node": "Callback", "type": "main", "index": 0}]]},
    })
    (OUT / "error.json").write_text(json.dumps(error, indent=2) + "\n")

    # Manifest with checksums and import order. import.py verifies this before upsert.
    order = ["step-analyze.json", "step-research.json", "step-script.json", "step-assets.json",
             "step-storyboard.json", "step-tts.json", "step-render.json", "step-qc.json",
             "step-approval.json", "step-publish.json", "callback.json", "orchestrator.json", "error.json"]
    manifest = {"schema": 1, "workflows": []}
    for fname in order:
        p = OUT / fname
        manifest["workflows"].append({
            "file": f"workflows/{fname}", "name": json.loads(p.read_text())["name"],
            "version": "1.0.0", "sha256": hashlib.sha256(p.read_bytes()).hexdigest(),
            "body_sha256": hashlib.sha256(json.dumps({
                "nodes": json.loads(p.read_text())["nodes"],
                "connections": json.loads(p.read_text())["connections"],
            }, sort_keys=True).encode()).hexdigest(),
            "active": False,
        })
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(order)} workflows to {OUT}")


if __name__ == "__main__":
    main()
