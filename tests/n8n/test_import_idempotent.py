"""End-to-end import test against a fake n8n API (no live n8n/deployment)."""
from __future__ import annotations

import json
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
IMPORT = ROOT / "n8n" / "import.py"


class Handler(BaseHTTPRequestHandler):
    workflows: dict[str, dict] = {}
    counter = 0

    def log_message(self, *args):  # silence test output
        pass

    def _send(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path.startswith("/api/v1/workflows"):
            self._send(200, list(Handler.workflows.values()))
        else:
            self._send(404, {"message": "not found"})

    def do_POST(self):
        if self.path != "/api/v1/workflows":
            return self._send(404, {"message": "not found"})
        length = int(self.headers.get("Content-Length", 0))
        wf = json.loads(self.rfile.read(length) or b"{}")
        Handler.counter += 1
        wf["id"] = f"wf-{Handler.counter}"
        wf["active"] = False
        Handler.workflows[wf["id"]] = wf
        self._send(201, wf)

    def do_PUT(self):
        if not self.path.startswith("/api/v1/workflows/"):
            return self._send(404, {"message": "not found"})
        wf_id = self.path.rsplit("/", 1)[-1]
        length = int(self.headers.get("Content-Length", 0))
        wf = json.loads(self.rfile.read(length) or b"{}")
        wf["id"] = wf_id
        wf["active"] = False
        Handler.workflows[wf_id] = wf
        self._send(200, wf)


def run_import(port: int, apply: bool, mapping: Path) -> subprocess.CompletedProcess:
    cmd = [
        sys.executable,
        str(IMPORT),
        "--base-url",
        f"http://127.0.0.1:{port}",
        "--mapping",
        str(mapping),
    ]
    if apply:
        cmd.append("--apply")
    return subprocess.run(cmd, capture_output=True, text=True, timeout=60)


def test_import_is_idempotent_and_inactive(tmp_path: Path):
    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    threading.Thread(target=server.serve_forever, daemon=True).start()
    Handler.workflows.clear()
    Handler.counter = 0
    mapping = tmp_path / "mapping.json"
    try:
        first = run_import(port, True, mapping)
        assert first.returncode == 0, first.stderr
        assert len(Handler.workflows) == 13, len(Handler.workflows)
        assert all(w["active"] is False for w in Handler.workflows.values())
        orchestrator = next(w for w in Handler.workflows.values() if w["name"] == "Top 5 Review — n8n orchestrator")
        blob = json.dumps(orchestrator["nodes"])
        assert "__SUB_" not in blob and "__CALLBACK_HELPER__" not in blob

        second = run_import(port, True, mapping)
        assert second.returncode == 0, second.stderr
        assert len(Handler.workflows) == 13, len(Handler.workflows)
        assert "0 workflow(s)" in second.stdout, second.stdout
    finally:
        server.shutdown()
