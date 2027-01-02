#!/usr/bin/env python3
"""Idempotently import the Top 5 n8n workflow package.

Default is dry-run. Use --apply only after reviewing the diff and after the user's
approval; the script never activates a workflow. It imports subworkflows first, resolves
the orchestrator's __SUB_* / __CALLBACK_HELPER__ placeholders to real IDs, and upserts by
name/body hash.

Env:
  N8N_BASE_URL   default http://n8n:5678
  N8N_API_KEY    required for --apply (or use N8N_USER/N8N_PASSWORD basic auth)
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent
MANIFEST = ROOT / "manifest.json"
MAPPING = ROOT / "mapping.json"

SUB_BY_PLACEHOLDER = {
    "__SUB_ANALYZE__": "step-analyze",
    "__SUB_RESEARCH__": "step-research",
    "__SUB_SCRIPT__": "step-script",
    "__SUB_ASSETS__": "step-assets",
    "__SUB_STORYBOARD__": "step-storyboard",
    "__SUB_TTS__": "step-tts",
    "__SUB_RENDER__": "step-render",
    "__SUB_QC__": "step-qc",
    "__SUB_APPROVAL__": "step-approval",
    "__SUB_PUBLISH__": "step-publish",
    "__CALLBACK_HELPER__": "callback-signer",
    "__ERROR_WORKFLOW__": "00 Error — Top 5 runs",
}


def _stable_nodes(nodes: list[dict]) -> list[dict]:
    """Ignore n8n-generated top-level webhookId values when comparing bodies."""
    return [{key: value for key, value in node.items() if key != "webhookId"} for node in nodes]


def body_hash(wf: dict) -> str:
    return hashlib.sha256(json.dumps({
        "nodes": _stable_nodes(wf.get("nodes", [])),
        "connections": wf.get("connections", {}),
    }, sort_keys=True).encode()).hexdigest()


class N8N:
    def __init__(self, base: str, api_key: str | None, user: str | None, password: str | None):
        self.base = base.rstrip("/")
        self.api_key = api_key
        self.user = user
        self.password = password

    def _request(self, method: str, path: str, body: dict | None = None) -> tuple[int, dict]:
        data = json.dumps(body).encode() if body is not None else None
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if self.api_key:
            headers["X-N8N-API-KEY"] = self.api_key
        if self.user:
            import base64
            headers["Authorization"] = "Basic " + base64.b64encode(
                f"{self.user}:{self.password or ''}".encode()
            ).decode()
        req = urllib.request.Request(self.base + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read().decode()
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode()
            try:
                parsed = json.loads(raw) if raw else {}
            except json.JSONDecodeError:
                parsed = {"raw": raw[:1000]}
            return exc.code, parsed

    def list(self) -> list[dict]:
        status, data = self._request("GET", "/api/v1/workflows?limit=500")
        if status >= 300:
            raise RuntimeError(f"list failed: {status} {data}")
        return data if isinstance(data, list) else data.get("data", [])

    @staticmethod
    def _payload(wf: dict) -> dict:
        """n8n's public API rejects read-only fields such as id/active/versionId."""
        return {
            key: wf[key]
            for key in ("name", "nodes", "connections", "settings", "staticData")
            if key in wf
        }

    def create(self, wf: dict) -> dict:
        status, data = self._request("POST", "/api/v1/workflows", self._payload(wf))
        if status >= 300:
            raise RuntimeError(f"create failed: {status} {data}")
        return data

    def update(self, wf_id: str, wf: dict) -> dict:
        status, data = self._request("PUT", f"/api/v1/workflows/{wf_id}", self._payload(wf))
        if status >= 300:
            raise RuntimeError(f"update failed: {status} {data}")
        return data


def resolve(wf: dict, ids: dict[str, str]) -> dict:
    """Replace __SUB_* placeholders with real workflow IDs, recursively in parameters."""
    def walk(value):
        if isinstance(value, str):
            return ids.get(value, value)
        if isinstance(value, list):
            return [walk(v) for v in value]
        if isinstance(value, dict):
            return {k: walk(v) for k, v in value.items()}
        return value
    return walk(wf)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--apply", action="store_true", help="write to n8n (default: dry-run)")
    ap.add_argument("--base-url", default=os.environ.get("N8N_BASE_URL", "http://n8n:5678"))
    ap.add_argument("--api-key", default=os.environ.get("N8N_API_KEY"))
    ap.add_argument("--user", default=os.environ.get("N8N_USER"))
    ap.add_argument("--password", default=os.environ.get("N8N_PASSWORD"))
    ap.add_argument("--mapping", default=os.environ.get("N8N_MAPPING_FILE", str(MAPPING)))
    args = ap.parse_args()
    mapping_path = Path(args.mapping)

    manifest = json.loads(MANIFEST.read_text())
    entries = manifest["workflows"]
    by_name = {e["name"]: e for e in entries}
    for e in entries:
        p = ROOT / e["file"]
        if hashlib.sha256(p.read_bytes()).hexdigest() != e["sha256"]:
            print(f"checksum mismatch: {e['file']}", file=sys.stderr)
            return 2

    client = N8N(args.base_url, args.api_key, args.user, args.password)
    try:
        existing = client.list()
    except Exception as exc:  # noqa: BLE001
        print(f"cannot reach n8n: {exc}", file=sys.stderr)
        print("Set N8N_BASE_URL/N8N_API_KEY (or N8N_USER/N8N_PASSWORD) and re-run.", file=sys.stderr)
        return 2

    by_api_name = {w.get("name"): w for w in existing}
    ids: dict[str, str] = {}
    actions: list[str] = []

    # Import dependency workflows first; the orchestrator/error workflows are last.
    ordered = [e for e in entries if e["name"] not in (
        "Top 5 Review — n8n orchestrator", "00 Error — Top 5 runs"
    )]

    for e in ordered:
        p = ROOT / e["file"]
        wf = json.loads(p.read_text())
        target_name = e["name"]
        if e["name"] in SUB_BY_PLACEHOLDER.values() or e["name"] == "callback-signer":
            # Subworkflows and the callback helper have no placeholders.
            pass
        current = by_api_name.get(target_name)
        if current is None:
            actions.append(f"create {target_name} (inactive)")
            if args.apply:
                created = client.create({**wf, "id": "", "active": False})
                ids[target_name] = created["id"]
                by_api_name[target_name] = created
            continue
        if body_hash(current) == body_hash(wf):
            ids[target_name] = current["id"]
            continue
        actions.append(f"update {target_name} (inactive; was active={current.get('active')})")
        if args.apply:
            updated = client.update(current["id"], {**wf, "id": current["id"], "active": False})
            ids[target_name] = updated["id"]
            by_api_name[target_name] = updated

    # Resolve orchestrator/error placeholders now that dependency IDs exist.
    for e in [x for x in entries if x["name"] in (
        "Top 5 Review — n8n orchestrator", "00 Error — Top 5 runs"
    )]:
        placeholder_ids = {p: ids[n] for p, n in SUB_BY_PLACEHOLDER.items() if n in ids}
        wf = resolve(json.loads((ROOT / e["file"]).read_text()), placeholder_ids)
        # Replace any remaining placeholders with a visible error rather than importing them.
        remaining = [k for k in SUB_BY_PLACEHOLDER if k in json.dumps(wf)]
        if remaining:
            print(f"unresolved placeholders in {e['file']}: {remaining}", file=sys.stderr)
            return 2
        current = by_api_name.get(e["name"])
        if current is None:
            actions.append(f"create {e['name']} (inactive)")
            if args.apply:
                created = client.create({**wf, "id": "", "active": False})
                ids[e["name"]] = created["id"]
                by_api_name[e["name"]] = created
        elif body_hash(current) == body_hash(wf):
            ids[e["name"]] = current["id"]
        else:
            actions.append(f"update {e['name']} (inactive; was active={current.get('active')})")
            if args.apply:
                updated = client.update(current["id"], {**wf, "id": current["id"], "active": False})
                ids[e["name"]] = updated["id"]
                by_api_name[e["name"]] = updated

    if args.apply:
        mapping_path.write_text(json.dumps({"ids": ids, "workflows": [
            {"name": e["name"], "id": ids.get(e["name"])} for e in entries
        ]}, indent=2) + "\n")
        print(f"imported/updated {len(actions)} workflow(s); all imported inactive.")
        for a in actions:
            print(" -", a)
        print("Activate explicitly in n8n only after approval; this script did not activate anything.")
    else:
        print(f"dry run: {len(actions)} action(s); no changes made.")
        for a in actions:
            print(" -", a)
        print("Re-run with --apply after approval.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
