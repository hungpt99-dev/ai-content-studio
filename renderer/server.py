#!/usr/bin/env python3
"""Deterministic placeholder renderer for the AI Content Studio installer.

This service implements the renderer contract used by the app:

  POST /render  Authorization: Bearer <token>  {"content_id": "..."}
  GET  /healthz

It writes a short placeholder MP4 into the shared renders volume and returns a
result object. It is not an AI video generator. Production deployments should
point RENDERER_URL at the real renderer; the bundled service exists so a fresh
Quick Install can run end to end and be verified.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import shutil
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

TOKEN_FILE = Path(os.environ.get("RENDERER_TOKEN_FILE", "/etc/top5-render/token"))
RENDERS = Path(os.environ.get("RENDERS_DIR", "/opt/top5-render/renders"))
PLACEHOLDER = Path(__file__).with_name("placeholder.mp4")
LOCK = RENDERS / ".render.lock"
PORT = int(os.environ.get("PORT", "8080"))
DURATION = 5.0


def read_token() -> str:
    try:
        return TOKEN_FILE.read_text(encoding="utf-8").strip()
    except OSError:
        return ""


def authorized(header: str | None) -> bool:
    expected = read_token()
    if not expected:
        return False
    return hmac.compare_digest(header or "", f"Bearer {expected}")


def clean_id(value: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]", "", str(value))[:64]


def write_json(path: Path, payload: dict) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True) + "\n", encoding="utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "AIStudioDemoRenderer/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        print(f"{self.address_string()} {fmt % args}", flush=True)

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
        self.send_response(code)
        self.send_header("content-type", "application/json; charset=utf-8")
        self.send_header("cache-control", "no-store")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] == "/healthz":
            remote = self.client_address[0]
            loopback = remote in {"127.0.0.1", "::1", "::ffff:127.0.0.1"}
            if not loopback and not authorized(self.headers.get("Authorization")):
                self._send(401, {"error": "unauthorized"})
                return
            self._send(200, {
                "status": "ok",
                "service": "ai-content-studio-demo-renderer",
                "renderer": "demo",
                "renders_dir": str(RENDERS),
                "duration_seconds": DURATION,
            })
            return
        self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.split("?", 1)[0] != "/render":
            self._send(404, {"error": "not found"})
            return
        if not authorized(self.headers.get("Authorization")):
            self._send(401, {"error": "unauthorized"})
            return
        try:
            length = int(self.headers.get("content-length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > 1024 * 1024:
            self._send(400, {"error": "invalid body size"})
            return
        try:
            body = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send(400, {"error": "invalid json"})
            return
        content_id = clean_id(str(body.get("content_id", "")))
        if not content_id:
            self._send(400, {"error": "content_id required"})
            return

        try:
            lock_fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            self._send(409, {"error": "render already in progress"})
            return
        except OSError as exc:
            self._send(500, {"error": "renders directory unavailable", "detail": str(exc)})
            return

        build = RENDERS / f"{content_id}-{int(time.time() * 1000)}"
        try:
            with os.fdopen(lock_fd, "w", encoding="utf-8") as handle:
                handle.write(str(os.getpid()))
            build.mkdir(parents=True, exist_ok=True)
            output = build / "final.mp4"
            shutil.copyfile(PLACEHOLDER, output)
            passed = output.is_file() and output.stat().st_size > 0
            # Include the content id so the hash is unique per render job even
            # though the demo payload is a fixed placeholder clip.
            digest = hashlib.sha256(output.read_bytes() + content_id.encode("utf-8")).hexdigest()
            result = {
                "file": str(output),
                "render_hash": digest,
                "qc_pass": passed,
                "qc_failures": 0 if passed else 1,
                "duration_seconds": DURATION,
                "width": 1080,
                "height": 1920,
                "renderer": "demo",
                "qc": {"summary": {"pass": passed, "failures": 0 if passed else 1}},
            }
            write_json(build / "result.json", result)
            self._send(200, result)
        except subprocess.SubprocessError as exc:
            self._send(500, {"error": "render failed", "detail": str(exc)[:2000]})
        except Exception as exc:
            self._send(500, {"error": "render failed", "detail": str(exc)[:2000]})
        finally:
            try:
                LOCK.unlink()
            except FileNotFoundError:
                pass


def main() -> None:
    RENDERS.mkdir(parents=True, exist_ok=True)
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"demo renderer listening on 0.0.0.0:{PORT}, renders={RENDERS}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()