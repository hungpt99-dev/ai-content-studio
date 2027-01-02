#!/usr/bin/env python3
"""Generate the n8n workflow package (JSON only; does not import or activate).

Workflows:
  orchestrator.json  -- webhook, full pipeline, render/QC, approval wait, publish block
  step-*.json        -- one subworkflow per production step
  callback.json      -- signed Studio callback helper
  error.json         -- error workflow (reports run.failed)

Configured URLs (read from the n8n runtime environment):
  STUDIO_BASE_URL  base URL for Studio API calls (fallback http://studio-api:8000)
  RENDERER_URL     renderer base URL (fallback http://renderer:8080)

n8n environment required:
  STUDIO_WEBHOOK_SECRET, STUDIO_CALLBACK_SECRET, RENDERER_TOKEN
  (n8n blocks N8N_-prefixed variables from $env expressions).
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "workflows"
OUT.mkdir(exist_ok=True)

DEFAULT_STUDIO_BASE_URL = "http://studio-api:8000"
DEFAULT_RENDERER_URL = "http://renderer:8080"
CALLBACK_HELPER = "__CALLBACK_HELPER__"
ERROR_WORKFLOW = "__ERROR_WORKFLOW__"
AI_CREDENTIAL_NAME = os.environ.get("N8N_AI_CREDENTIAL_NAME", "AI Gateway")
AI_CREDENTIAL_ID = os.environ.get("N8N_AI_CREDENTIAL_ID", "").strip()


def api_url(path: str) -> str:
    default = f"{DEFAULT_STUDIO_BASE_URL}{path}"
    return (
        "={{ $env.STUDIO_BASE_URL ? ($env.STUDIO_BASE_URL + '"
        + path
        + "') : '"
        + default
        + "' }}"
    )


RENDER_SCRIPT_URL = (
    "={{ $env.RENDERER_URL ? ($env.RENDERER_URL + '/render-script') : '"
    + DEFAULT_RENDERER_URL
    + "/render-script' }}"
)


def dump_workflow(wf: dict) -> str:
    return json.dumps(wf, indent=2) + "\n"


def node(
    name: str,
    typ: str,
    params: dict,
    pos: list[int],
    type_version: float | int = 1,
    webhook_id: str | None = None,
    credentials: dict | None = None,
) -> dict:
    item = {
        "name": name,
        "type": typ,
        "typeVersion": type_version,
        "position": pos,
        "parameters": params,
        "id": str(int(hashlib.sha256(f"{name}:{typ}".encode()).hexdigest()[:16], 16) % (10**20)),
    }
    if webhook_id:
        item["webhookId"] = webhook_id
    if credentials:
        item["credentials"] = credentials
    return item


def set_node(name: str, values: dict[str, str], pos: list[int]) -> dict:
    assignments = [
        {"id": f"a{i}", "name": key, "value": value, "type": "string"}
        for i, (key, value) in enumerate(values.items())
    ]
    return node(name, "n8n-nodes-base.set", {"assignments": {"assignments": assignments}, "options": {}}, pos, 3.4)


def http_node(
    name: str,
    url_expr: str,
    method: str = "POST",
    pos: list[int] | None = None,
    body_expr: str | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 300000,
) -> dict:
    params: dict = {
        "method": method,
        "url": url_expr,
        "authentication": "none",
        "options": {"timeout": timeout},
    }
    if body_expr is not None:
        params["sendBody"] = True
        params["specifyBody"] = "json"
        params["jsonBody"] = body_expr
    if headers:
        params["sendHeaders"] = True
        params["specifyHeaders"] = "keypair"
        params["headerParameters"] = {
            "parameters": [{"name": key, "value": value} for key, value in headers.items()]
        }
    return node(name, "n8n-nodes-base.httpRequest", params, pos or [220, 0], 4.2)


def execute_node(
    name: str,
    placeholder: str,
    pos: list[int],
    input_expr: str = "{{ $json }}",
    output: str = "first",
) -> dict:
    return node(
        name,
        "n8n-nodes-base.executeWorkflow",
        {
            "source": "database",
            "workflowId": {"__rl": True, "mode": "id", "value": placeholder},
            "workflowName": "",
            "options": {"waitForSubWorkflow": True},
        },
        pos,
        1.4,
    )


def _llm_node() -> dict:
    node_ = http_node(
        "Call LLM",
        "={{ $json.llm_url }}",
        "POST",
        [440, 0],
        body_expr=("={{ JSON.stringify({ model: $json.model, messages: ["
                   "{ role: 'system', content: $json.system_prompt }, "
                   "{ role: 'user', content: $json.prompt }], "
                   "temperature: 0.2, max_tokens: 6000 }) }}"),
        timeout=180000,
    )
    node_["parameters"]["authentication"] = "genericCredentialType"
    node_["parameters"]["genericAuthType"] = "httpHeaderAuth"
    node_["parameters"]["httpHeaderAuth"] = {"name": AI_CREDENTIAL_NAME}
    node_["parameters"]["sendHeaders"] = True
    node_["parameters"]["specifyHeaders"] = "keypair"
    node_["parameters"]["headerParameters"] = {"parameters": [
        {"name": "x-opencode-session", "value": "={{ 'studio-' + $execution.id }}"},
        {"name": "User-Agent", "value": "ai-content-studio/1.0"},
        {"name": "Accept", "value": "application/json"},
    ]}
    if AI_CREDENTIAL_ID:
        node_["credentials"] = {"httpHeaderAuth": {"id": AI_CREDENTIAL_ID, "name": AI_CREDENTIAL_NAME}}
    return node_


def code_node(name: str, js: str, pos: list[int]) -> dict:
    return node(name, "n8n-nodes-base.code", {"jsCode": js, "mode": "runOnceForAllItems"}, pos, 2)


def connect(connections: dict, source: str, target: str, source_index: int = 0, target_index: int = 0) -> None:
    connections.setdefault(source, {"main": [[], []]})
    while len(connections[source]["main"]) <= source_index:
        connections[source]["main"].append([])
    connections[source]["main"][source_index].append({"node": target, "type": "main", "index": target_index})


def workflow(
    name: str,
    nodes: list[dict],
    connections: dict,
    active: bool = False,
    settings: dict | None = None,
) -> dict:
    return {
        "name": name,
        "nodes": nodes,
        "connections": connections,
        "settings": settings
        or {
            "saveExecutionProgress": True,
            "saveManualExecutions": True,
            "callerPolicy": "workflowsFromSameOwner",
        },
        "staticData": {},
        "pinData": {},
        "meta": {"templateCredsSetupCompleted": True},
        "tags": [],
        "active": active,
        "versionId": "1",
        "id": "",
        "isArchived": False,
    }


def callback_subworkflow() -> dict:
    code = r"""
const K = [
  0x428a2f98,0x71374491,0xb5c0fbcf,0xe9b5dba5,0x3956c25b,0x59f111f1,0x923f82a4,0xab1c5ed5,
  0xd807aa98,0x12835b01,0x243185be,0x550c7dc3,0x72be5d74,0x80deb1fe,0x9bdc06a7,0xc19bf174,
  0xe49b69c1,0xefbe4786,0x0fc19dc6,0x240ca1cc,0x2de92c6f,0x4a7484aa,0x5cb0a9dc,0x76f988da,
  0x983e5152,0xa831c66d,0xb00327c8,0xbf597fc7,0xc6e00bf3,0xd5a79147,0x06ca6351,0x14292967,
  0x27b70a85,0x2e1b2138,0x4d2c6dfc,0x53380d13,0x650a7354,0x766a0abb,0x81c2c92e,0x92722c85,
  0xa2bfe8a1,0xa81a664b,0xc24b8b70,0xc76c51a3,0xd192e819,0xd6990624,0xf40e3585,0x106aa070,
  0x19a4c116,0x1e376c08,0x2748774c,0x34b0bcb5,0x391c0cb3,0x4ed8aa4a,0x5b9cca4f,0x682e6ff3,
  0x748f82ee,0x78a5636f,0x84c87814,0x8cc70208,0x90befffa,0xa4506ceb,0xbef9a3f7,0xc67178f2,
];
function utf8(str) {
  const bytes = [];
  for (let i = 0; i < str.length; i++) {
    let code = str.charCodeAt(i);
    if (code < 0x80) bytes.push(code);
    else if (code < 0x800) bytes.push(0xc0 | (code >> 6), 0x80 | (code & 0x3f));
    else if (code >= 0xd800 && code <= 0xdbff && i + 1 < str.length) {
      const next = str.charCodeAt(++i);
      code = 0x10000 + ((code & 0x3ff) << 10) + (next & 0x3ff);
      bytes.push(0xf0 | (code >> 18), 0x80 | ((code >> 12) & 0x3f), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
    } else bytes.push(0xe0 | (code >> 12), 0x80 | ((code >> 6) & 0x3f), 0x80 | (code & 0x3f));
  }
  return bytes;
}
function sha256(bytes) {
  const H = [0x6a09e667,0xbb67ae85,0x3c6ef372,0xa54ff53a,0x510e527f,0x9b05688c,0x1f83d9ab,0x5be0cd19];
  const padded = bytes.slice();
  const bitLen = bytes.length * 8;
  const hi = Math.floor(bitLen / 4294967296);
  const lo = bitLen >>> 0;
  padded.push(0x80);
  while (padded.length % 64 !== 56) padded.push(0);
  padded.push((hi >>> 24) & 255, (hi >>> 16) & 255, (hi >>> 8) & 255, hi & 255);
  padded.push((lo >>> 24) & 255, (lo >>> 16) & 255, (lo >>> 8) & 255, lo & 255);
  const W = new Uint32Array(64);
  for (let off = 0; off < padded.length; off += 64) {
    for (let i = 0; i < 16; i++) {
      W[i] = ((padded[off + i * 4] << 24) | (padded[off + i * 4 + 1] << 16) | (padded[off + i * 4 + 2] << 8) | padded[off + i * 4 + 3]) >>> 0;
    }
    for (let i = 16; i < 64; i++) {
      const s0 = ((W[i - 15] >>> 7) | (W[i - 15] << 25)) ^ ((W[i - 15] >>> 18) | (W[i - 15] << 14)) ^ (W[i - 15] >>> 3);
      const s1 = ((W[i - 2] >>> 17) | (W[i - 2] << 15)) ^ ((W[i - 2] >>> 19) | (W[i - 2] << 13)) ^ (W[i - 2] >>> 10);
      W[i] = (W[i - 16] + s0 + W[i - 7] + s1) >>> 0;
    }
    let [a, b, c, d, e, f, g, h] = H;
    for (let i = 0; i < 64; i++) {
      const S1 = ((e >>> 6) | (e << 26)) ^ ((e >>> 11) | (e << 21)) ^ ((e >>> 25) | (e << 7));
      const ch = (e & f) ^ (~e & g);
      const t1 = (h + S1 + ch + K[i] + W[i]) >>> 0;
      const S0 = ((a >>> 2) | (a << 30)) ^ ((a >>> 13) | (a << 19)) ^ ((a >>> 22) | (a << 10));
      const maj = (a & b) ^ (a & c) ^ (b & c);
      const t2 = (S0 + maj) >>> 0;
      h = g; g = f; f = e; e = (d + t1) >>> 0;
      d = c; c = b; b = a; a = (t1 + t2) >>> 0;
    }
    H[0] = (H[0] + a) >>> 0; H[1] = (H[1] + b) >>> 0; H[2] = (H[2] + c) >>> 0; H[3] = (H[3] + d) >>> 0;
    H[4] = (H[4] + e) >>> 0; H[5] = (H[5] + f) >>> 0; H[6] = (H[6] + g) >>> 0; H[7] = (H[7] + h) >>> 0;
  }
  const out = [];
  for (const x of H) out.push((x >>> 24) & 255, (x >>> 16) & 255, (x >>> 8) & 255, x & 255);
  return out;
}
function hmacSha256(keyStr, msg) {
  let key = utf8(keyStr);
  if (key.length > 64) key = sha256(key);
  while (key.length < 64) key.push(0);
  const inner = key.map((b) => b ^ 0x36).concat(utf8(msg));
  const outer = key.map((b) => b ^ 0x5c).concat(sha256(inner));
  return sha256(outer).map((b) => b.toString(16).padStart(2, '0')).join('');
}
const secret = $env.STUDIO_CALLBACK_SECRET || '';
const token = $env.STUDIO_WEBHOOK_SECRET || '';
const body = JSON.stringify($json.payload || {});
const ts = Math.floor(Date.now() / 1000).toString();
const signature = 'sha256=' + hmacSha256(secret, ts + '.' + body);
return [{ json: {
  callback_url: $json.callback_url || '',
  body,
  headers: {
    'X-Studio-Token': token,
    'X-N8N-Timestamp': ts,
    'X-N8N-Signature': signature,
    'Content-Type': 'application/json',
  },
}}];
"""
    http = http_node("POST callback", "={{ $json.callback_url }}", "POST", [460, 0], timeout=30000)
    http["parameters"]["sendBody"] = True
    http["parameters"]["contentType"] = "raw"
    http["parameters"]["rawContentType"] = "application/json"
    http["parameters"]["body"] = "={{ $json.body }}"
    http["onError"] = "continueRegularOutput"
    http["parameters"]["sendHeaders"] = True
    http["parameters"]["specifyHeaders"] = "keypair"
    http["parameters"]["headerParameters"] = {"parameters": [
        {"name": "X-Studio-Token", "value": "={{ $json.headers['X-Studio-Token'] }}"},
        {"name": "X-N8N-Timestamp", "value": "={{ $json.headers['X-N8N-Timestamp'] }}"},
        {"name": "X-N8N-Signature", "value": "={{ $json.headers['X-N8N-Signature'] }}"},
    ]}
    nodes = [
        node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
        code_node("Sign", code, [240, 0]),
        http,
    ]
    connections = {
        "Start": {"main": [[{"node": "Sign", "type": "main", "index": 0}]]},
        "Sign": {"main": [[{"node": "POST callback", "type": "main", "index": 0}]]},
    }
    return workflow("callback-signer", nodes, connections)


def main() -> None:
    studio_headers = {"X-Studio-Token": "={{ $env.STUDIO_WEBHOOK_SECRET }}"}
    renderer_headers = {"Authorization": "={{ 'Bearer ' + ($env.RENDERER_TOKEN || '') }}"}

    step_script_js = r"""
const input = $json || {};
const baseUrl = String($env.LLM_BASE_URL || '').replace(/\/+$/, '');
const model = String($env.LLM_MODEL || '');
const spec = input.spec || {};
const shots = spec.shots || input.shots || [];
if (!baseUrl || !model) {
  throw new Error('llm_config_missing: set LLM_BASE_URL and LLM_MODEL in the n8n environment');
}
const prompt = [
  "You write short-form vertical video scripts. Return strict JSON only with hook, scenes (id,start,dur,narration,subtitle,title,visual,bullets), verdict, cta.",
  "Never reuse footage, audio, music, logos, or faces from a reference video.",
  "",
  `Topic: ${input.topic || 'Top 5'}`,
  "",
  "Shots:",
  JSON.stringify(shots, null, 2),
  "",
  "Write exactly 4 scenes for a 1080x1920 vertical video. Keep each scene concise: narration <= 30 words, subtitle <= 12 words. Each scene needs subtitle and narration. Return the JSON object only.",
].join("\n");
return [{ json: { ...input, ok: true, llm_url: `${baseUrl}/chat/completions`, model, prompt,
  system_prompt: spec.prompts?.global_prompt || "Return JSON only." } }];
"""
    step_script_parse_js = r"""
const input = $('Build request').first().json || {};
const resp = $json || {};
const content = resp?.choices?.[0]?.message?.content || resp?.text || null;
let raw = null;
if (content) {
  try { raw = JSON.parse(String(content).replace(/^```(?:json)?\n|```$/g, '').trim()); } catch { raw = null; }
}
if (!raw || !Array.isArray(raw.scenes) || raw.scenes.length === 0) {
  throw new Error('script_failed: invalid_script: The model returned no usable script scenes.');
}
let cursor = 0;
const scenes = [];
for (const s of raw.scenes.slice(0, 100)) {
  if (!s || typeof s !== 'object') continue;
  const dur = Math.max(1, Math.min(Number(s.dur || s.duration || 5) || 5, 120));
  const subtitle = String(s.subtitle || s.caption || s.narration || s.title || '').slice(0, 500);
  const narration = String(s.narration || subtitle || s.title || '').slice(0, 2000);
  if (!narration.trim()) continue;
  scenes.push({
    id: String(s.id || `s${scenes.length + 1}`),
    start: s.start != null ? Number(s.start) : cursor,
    dur,
    narration,
    subtitle: subtitle || narration.slice(0, 500),
    title: String(s.title || subtitle || `Scene ${scenes.length + 1}`).slice(0, 200),
    visual: String(s.visual || 'text_card').slice(0, 200),
    bullets: Array.isArray(s.bullets) ? s.bullets : [],
  });
  cursor += dur;
}
if (scenes.length === 0) {
  throw new Error('script_failed: invalid_script: The model returned no usable script scenes.');
}
const script = {
  hook: String(raw.hook || scenes[0].subtitle || '').slice(0, 500),
  scenes,
  verdict: String(raw.verdict || '').slice(0, 1000),
  cta: String(raw.cta || '').slice(0, 500),
};
return [{ json: { ...input, ok: true, script } }];
"""
    step_tts_return = r"""
const input = $('Start').first().json || {};
const resp = $json || {};
if (resp.ok === false) {
  throw new Error(`tts_failed: ${resp.error_code || 'tts_failed'}: ${resp.message || 'TTS synthesis failed'}`);
}
return [{ json: { ...input, ...resp, ok: true,
  content_id: input.content_id, template_id: input.template_id, topic: input.topic,
  project_id: input.project_id, callback_url: input.callback_url,
  script: input.script, storyboard: input.storyboard, assets: input.assets } }];
"""
    step_assets_js = r"""
const input = $json || {};
const spec = input.spec || {};
const shots = spec.shots || input.shots || [];
const assets = shots.map((shot, index) => ({
  id: `card_${index}`,
  kind: "text_card",
  label: shot.label || `Shot ${index + 1}`,
  source: "generated_text_card",
  prompt: shot.prompts?.global_prompt || spec.prompts?.global_prompt || "",
  settings: shot.settings || {},
}));
return [{ json: { ...input, ok: true, assets,
  notes: ["Text/caption renderer uses generated scene cards; no external image assets are required."] } }];
"""
    step_storyboard_js = r"""
const input = $json || {};
const script = input.script || {};
const spec = input.spec || {};
const shots = spec.shots || [];
const scenes = (script.scenes || []).map((scene, index) => ({
  id: scene.id || `s${index + 1}`,
  start: Number(scene.start) || 0,
  dur: Number(scene.dur) || 6,
  narration: scene.narration || "",
  subtitle: scene.subtitle || scene.narration || "",
  title: scene.title || scene.subtitle || `Shot ${index + 1}`,
  visual: scene.visual || shots[index]?.method || "text_card",
  bullets: scene.bullets || [],
  captions: scene.captions || [],
  settings: shots[index]?.settings || {},
}));
return [{ json: { ...input, ok: true, storyboard: { scenes, notes: [] }, script } }];
"""
    step_render_return = r"""
const input = $('Start').first().json || {};
const out = $json || {};
return [{ json: { ...input, ok: out.ok !== false && out.qc_pass !== false, render_output: out,
  content_id: input.content_id, template_id: input.template_id, callback_url: input.callback_url,
  project_id: input.project_id, run_id: input.run_id, attempt: input.attempt } }];
"""
    qc_js = r"""
const input = $('Start').first().json || {};
const out = input.render_output || {};
const failures = [];
if (!out.video_path && !out.file) failures.push('missing video_path');
if (out.qc_pass === false) failures.push('renderer qc_pass=false');
if (Array.isArray(out.qc_failures_detail)) failures.push(...out.qc_failures_detail);
return [{ json: { ...input, ok: failures.length === 0, failures, render_output: out } }];
"""
    approval_js = r"""
const input = $json || {};
const payload = {
  event: 'approval.requested',
  run_id: input.run_id,
  attempt: input.attempt || 1,
  step_key: 'approval',
  order_index: 8,
  status: 'waiting',
  step_name: 'Approval',
  output: { template_id: input.template_id, content_id: input.content_id,
            video_path: input.render_output?.video_path || input.render_output?.file || null },
};
return [{ json: { ...input, event: 'approval.requested', payload, callback_url: input.callback_url } }];
"""
    publish_js = r"""
const input = $json || {};
const payload = {
  event: 'publish.requested',
  run_id: input.run_id,
  attempt: input.attempt || 1,
  step_key: 'publish',
  order_index: 9,
  status: 'blocked',
  step_name: 'Publish',
  error: 'Publishing is disabled; no social adapter is configured.',
};
return [{ json: { ...input, event: 'publish.requested', payload, callback_url: input.callback_url } }];
"""
    files = {
        "step-analyze.json": workflow("step-analyze", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            http_node(
                "Load template",
                api_url("/api/pipeline/template"),
                "POST",
                [220, 0],
                body_expr="={{ JSON.stringify({ template_id: $json.template_id || null }) }}",
                headers=studio_headers,
                timeout=30000,
            ),
            code_node("Return", r"""
const input = $('Start').first().json || {};
const resp = $json || {};
if (resp.ok === false) throw new Error(`template_load_failed: ${resp.error_code || 'template_failed'}: ${resp.message || 'template not found'}`);
return [{ json: { ...input, ...resp, ok: true, spec: resp.spec || {}, shots: resp.shots || resp.spec?.shots || [] } }];
""", [440, 0]),
        ], {
            "Start": {"main": [[{"node": "Load template", "type": "main", "index": 0}]]},
            "Load template": {"main": [[{"node": "Return", "type": "main", "index": 0}]]},
        }),
        "step-research.json": workflow("step-research", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Return", r"""
const input = $json || {};
return [{ json: { ...input, ok: true, notes: [] } }];
""", [220, 0]),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-script.json": workflow("step-script", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Build request", step_script_js, [220, 0]),
            _llm_node(),
            code_node("Parse script", step_script_parse_js, [660, 0]),
        ], {
            "Start": {"main": [[{"node": "Build request", "type": "main", "index": 0}]]},
            "Build request": {"main": [[{"node": "Call LLM", "type": "main", "index": 0}]]},
            "Call LLM": {"main": [[{"node": "Parse script", "type": "main", "index": 0}]]},
        }),
        "step-assets.json": workflow("step-assets", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Build assets", step_assets_js, [220, 0]),
        ], {"Start": {"main": [[{"node": "Build assets", "type": "main", "index": 0}]]}}),
        "step-storyboard.json": workflow("step-storyboard", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Build storyboard", step_storyboard_js, [220, 0]),
        ], {"Start": {"main": [[{"node": "Build storyboard", "type": "main", "index": 0}]]}}),
        "step-tts.json": workflow("step-tts", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            http_node(
                "Synthesize speech",
                api_url("/api/pipeline/tts"),
                "POST",
                [220, 0],
                body_expr=("={{ JSON.stringify({ content_id: $json.content_id, storyboard: $json.storyboard || null, "
                           "script: $json.script || null }) }}"),
                headers=studio_headers,
                timeout=600000,
            ),
            code_node("Return", step_tts_return, [440, 0]),
        ], {
            "Start": {"main": [[{"node": "Synthesize speech", "type": "main", "index": 0}]]},
            "Synthesize speech": {"main": [[{"node": "Return", "type": "main", "index": 0}]]},
        }),
        "step-render.json": workflow("step-render", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            http_node(
                "Render",
                RENDER_SCRIPT_URL,
                "POST",
                [220, 0],
                body_expr=("={{ JSON.stringify({ content_id: $json.content_id, template_id: $json.template_id, "
                           "topic: $json.topic, script: $json.script || {}, storyboard: $json.storyboard || {}, "
                           "assets: $json.assets || [], audio_path: $json.audio_path || null, "
                           "require_audio: true, width: 1080, height: 1920, fps: 30 }) }}"),
                headers=renderer_headers,
                timeout=900000,
            ),
            code_node("Return", step_render_return, [440, 0]),
        ], {
            "Start": {"main": [[{"node": "Render", "type": "main", "index": 0}]]},
            "Render": {"main": [[{"node": "Return", "type": "main", "index": 0}]]},
        }),
        "step-qc.json": workflow("step-qc", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Return", qc_js, [220, 0]),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-approval.json": workflow("step-approval", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Return", approval_js, [220, 0]),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
        "step-publish.json": workflow("step-publish", [
            node("Start", "n8n-nodes-base.executeWorkflowTrigger", {"inputSource": "passthrough"}, [0, 0], 1.1),
            code_node("Return", publish_js, [220, 0]),
        ], {"Start": {"main": [[{"node": "Return", "type": "main", "index": 0}]]}}),
    }
    for fname, wf in files.items():
        (OUT / fname).write_text(dump_workflow(wf))
    (OUT / "callback.json").write_text(dump_workflow(callback_subworkflow()))

    nodes: list[dict] = []
    connections: dict = {}
    nodes.append(node("Webhook", "n8n-nodes-base.webhook", {
        "httpMethod": "POST",
        "path": "pipeline-run",
        "responseMode": "onReceived",
        "options": {},
    }, [-420, 0], 2, webhook_id="pipeline-run"))
    nodes.append(set_node("Input", {
        "run_id": "={{ $json.body.run_id || $json.run_id || '' }}",
        "attempt": "={{ $json.body.attempt || 1 }}",
        "content_id": "={{ $json.body.content_id || $json.content_id || '' }}",
        "project_id": "={{ $json.body.project_id || '' }}",
        "template_id": "={{ $json.body.template_id || '' }}",
        "template_version": "={{ $json.body.template_version || '1.0.0' }}",
        "topic": "={{ $json.body.topic || 'Top 5' }}",
        "assets": "={{ $json.body.assets || [] }}",
        "callback_url": "={{ $json.body.callback_url || '' }}",
        "idempotency_key": "={{ $json.body.idempotency_key || '' }}",
    }, [-200, 0]))
    nodes.append(set_node("Callback context", {
        "run_id": "={{ $json.run_id }}",
        "attempt": "={{ $json.attempt }}",
        "content_id": "={{ $json.content_id }}",
        "project_id": "={{ $json.project_id }}",
        "template_id": "={{ $json.template_id }}",
        "topic": "={{ $json.topic }}",
        "callback_url": "={{ $json.callback_url }}",
    }, [0, 0]))
    nodes.append(code_node("Run started", r"""
const ctx = $('Callback context').first().json || {};
const payload = {
  event: 'run.started',
  run_id: ctx.run_id,
  attempt: Number(ctx.attempt || 1),
  n8n_execution_id: String($execution.id),
  delivery_id: `${ctx.run_id || 'run'}-started-${$execution.id}`,
};
return [{ json: { payload, callback_url: ctx.callback_url } }];
""", [220, -180]))
    nodes.append(execute_node("Send started callback", CALLBACK_HELPER, [440, -180]))
    nodes.append(execute_node("Full analyze", "__SUB_ANALYZE__", [220, 0]))
    nodes.append(execute_node("Full research", "__SUB_RESEARCH__", [440, 0]))
    nodes.append(execute_node("Full script", "__SUB_SCRIPT__", [660, 0]))
    nodes.append(execute_node("Full assets", "__SUB_ASSETS__", [880, 0]))
    nodes.append(execute_node("Full storyboard", "__SUB_STORYBOARD__", [1100, 0]))
    nodes.append(execute_node("Full tts", "__SUB_TTS__", [1320, 0]))
    nodes.append(execute_node("Render", "__SUB_RENDER__", [1540, 0]))
    nodes.append(execute_node("QC", "__SUB_QC__", [1760, 0]))
    nodes.append(code_node("Render callback", r"""
const ctx = $('Callback context').first().json || {};
const qc = $json || {};
const out = qc.render_output || {};
const delivery = `${ctx.run_id || 'run'}-render-${out.render_hash || 'none'}`;
const payload = {
  event: 'step.completed',
  run_id: ctx.run_id,
  attempt: Number(ctx.attempt || 1),
  step_key: 'render',
  order_index: 6,
  status: 'succeeded',
  delivery_id: delivery,
  output: {
    video_path: out.video_path || out.file || null,
    width: out.width,
    height: out.height,
    duration_seconds: out.duration_seconds,
    qc_pass: out.qc_pass === true,
    render_hash: out.render_hash,
    captions_burned: out.captions_burned === true,
    tts_status: out.tts_status,
    qc: out.qc || {},
    script: qc.script || null,
    storyboard: qc.storyboard || null,
    assets: Array.isArray(qc.assets) ? qc.assets : [],
  },
};
return [{ json: { payload, callback_url: ctx.callback_url, qc_result: qc } }];
""", [1980, 0]))
    nodes.append(execute_node("Send render callback", CALLBACK_HELPER, [2200, 0]))
    nodes.append(code_node("Restore QC", r"""
const sent = $('Send render callback').first().json || {};
const result = $('Render callback').first().json.qc_result || {};
if (sent.ok !== true) {
  return [{ json: { ...result, ok: false,
    failures: [...(result.failures || []), `render callback failed: ${sent.message || 'unknown'}`] } }];
}
return [{ json: result }];
""", [2420, 0]))
    nodes.append(node("QC passed", "n8n-nodes-base.if", {
        "conditions": {"options": {"caseSensitive": True, "typeVersion": 2, "conditions": [{
            "id": "c1",
            "leftValue": "={{ $json.ok === true }}",
            "rightValue": True,
            "operator": {"type": "boolean", "operation": "true"},
            "singleValue": True,
        }]}, "combinator": "and"}, "options": {}
    }, [2640, 0], 2))
    nodes.append(code_node("Fail QC", r"""
const ctx = $('Callback context').first().json || {};
const qc = $json || {};
const payload = {
  event: 'run.failed',
  run_id: ctx.run_id,
  attempt: Number(ctx.attempt || 1),
  step_key: 'qc',
  status: 'failed',
  delivery_id: `${ctx.run_id || 'run'}-qc-failed-${$execution.id}`,
  error: JSON.stringify(qc.failures || ['QC failed']),
};
return [{ json: { payload, callback_url: ctx.callback_url } }];
""", [2860, 220]))
    nodes.append(execute_node("Full approval", "__SUB_APPROVAL__", [2860, -120]))
    nodes.append(code_node("Approval callback", r"""
const approval = $json || {};
const payload = {
  ...(approval.payload || {}),
  delivery_id: `${approval.payload?.run_id || 'run'}-approval-${approval.payload?.attempt || 1}`,
};
return [{ json: { payload, callback_url: approval.callback_url } }];
""", [3080, -120]))
    nodes.append(execute_node("Send approval callback", CALLBACK_HELPER, [3300, -120]))
    nodes.append(execute_node("Send failure callback", CALLBACK_HELPER, [3080, 220]))

    connect(connections, "Webhook", "Input")
    connect(connections, "Input", "Callback context")
    connect(connections, "Callback context", "Run started")
    connect(connections, "Run started", "Send started callback")
    connect(connections, "Callback context", "Full analyze")
    connect(connections, "Full analyze", "Full research")
    connect(connections, "Full research", "Full script")
    connect(connections, "Full script", "Full assets")
    connect(connections, "Full assets", "Full storyboard")
    connect(connections, "Full storyboard", "Full tts")
    connect(connections, "Full tts", "Render")
    connect(connections, "Render", "QC")
    connect(connections, "QC", "Render callback")
    connect(connections, "Render callback", "Send render callback")
    connect(connections, "Send render callback", "Restore QC")
    connect(connections, "Restore QC", "QC passed")
    connect(connections, "QC passed", "Full approval", 0, 0)
    connect(connections, "QC passed", "Fail QC", 1, 0)
    connect(connections, "Fail QC", "Send failure callback")
    connect(connections, "Full approval", "Approval callback")
    connect(connections, "Approval callback", "Send approval callback")

    orchestrator = workflow(
        "Top 5 Review — n8n orchestrator",
        nodes,
        connections,
        settings={
            "saveExecutionProgress": True,
            "saveManualExecutions": True,
            "callerPolicy": "workflowsFromSameOwner",
        },
    )
    (OUT / "orchestrator.json").write_text(dump_workflow(orchestrator))

    error_nodes = [
        node("Error trigger", "n8n-nodes-base.errorTrigger", {}, [0, 0], 1),
        code_node("Record failure", r"""
const data = $json || {};
const run_id = data.run_id || data.execution?.workflowData?.[0]?.run_id || '';
return [{ json: {
  event: 'run.failed',
  payload: {
    event: 'run.failed', run_id, attempt: 1, step_key: 'error', status: 'failed',
    delivery_id: `${run_id || 'run'}-error-${Date.now()}`,
    error: data.error?.message || 'Workflow error',
  },
  callback_url: data.callback_url || '',
}}];
""", [240, 0]),
        execute_node("Callback", CALLBACK_HELPER, [460, 0], "{{ $json }}"),
    ]
    error_wf = workflow("00 Error — Top 5 runs", error_nodes, {
        "Error trigger": {"main": [[{"node": "Record failure", "type": "main", "index": 0}]]},
        "Record failure": {"main": [[{"node": "Callback", "type": "main", "index": 0}]]},
    })
    (OUT / "error.json").write_text(dump_workflow(error_wf))

    order = [
        "step-analyze.json", "step-research.json", "step-script.json", "step-assets.json",
        "step-storyboard.json", "step-tts.json", "step-render.json", "step-qc.json",
        "step-approval.json", "step-publish.json", "callback.json", "orchestrator.json", "error.json",
    ]
    manifest = {"schema": 1, "workflows": []}
    for fname in order:
        path = OUT / fname
        data = json.loads(path.read_text())
        manifest["workflows"].append({
            "file": f"workflows/{fname}",
            "name": data["name"],
            "version": "1.0.0",
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest(),
            "body_sha256": hashlib.sha256(json.dumps({
                "nodes": data["nodes"],
                "connections": data["connections"],
            }, sort_keys=True).encode()).hexdigest(),
            "active": False,
        })
    (ROOT / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n")
    print(f"wrote {len(order)} workflows to {OUT}")


if __name__ == "__main__":
    main()
