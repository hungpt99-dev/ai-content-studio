#!/usr/bin/env python3
"""AI Content Studio command-line client.

Examples:
  ai-studio --base-url http://127.0.0.1:8080 health
  ai-studio --base-url http://127.0.0.1:8080 projects
  ai-studio --base-url http://127.0.0.1:8080 content <project-id>
  ai-studio --base-url http://127.0.0.1:8080 render <content-id>
  ai-studio --base-url http://127.0.0.1:8080 job <render-job-id>

Auth: the web app uses an httpOnly session cookie, so the CLI either takes
--token (a JWT/session credential) or logs in with --email/--password. No
credentials are committed or echoed.
"""
from __future__ import annotations

import argparse
import json
import sys
import uuid

import httpx


def _client(base: str, token: str | None, email: str | None, password: str | None) -> httpx.Client:
    client = httpx.Client(base_url=base, timeout=20)
    if token:
        client.headers["Authorization"] = f"Bearer {token}"
    elif email and password:
        r = client.post("/api/auth/login", json={"email": email, "password": password})
        if r.status_code >= 400:
            raise SystemExit(f"login failed: {r.status_code} {r.text[:300]}")
    return client


def _main() -> int:
    p = argparse.ArgumentParser(prog="ai-studio", description="AI Content Studio CLI")
    p.add_argument("--base-url", default="http://127.0.0.1:8080")
    p.add_argument("--token")
    p.add_argument("--email")
    p.add_argument("--password")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("health")
    sub.add_parser("projects")
    c = sub.add_parser("content")
    c.add_argument("project_id")
    c.add_argument("--limit", type=int, default=50)
    r = sub.add_parser("render")
    r.add_argument("content_id")
    r.add_argument("--scope", default="full")
    j = sub.add_parser("job")
    j.add_argument("job_id")
    j.add_argument("--publishing", action="store_true")

    args = p.parse_args()
    client = _client(args.base_url, args.token, args.email, args.password)
    try:
        if args.cmd == "health":
            print(json.dumps(client.get("/api/health").json(), indent=2, default=str))
        elif args.cmd == "projects":
            print(json.dumps(client.get("/api/v1/projects").json(), indent=2, default=str))
        elif args.cmd == "content":
            print(json.dumps(client.get(f"/api/v1/projects/{args.project_id}/content",
                                       params={"limit": args.limit}).json(), indent=2, default=str))
        elif args.cmd == "render":
            r = client.post(f"/api/v1/content/{args.content_id}/render",
                            json={"scope": args.scope})
            print(json.dumps(r.json(), indent=2, default=str))
        elif args.cmd == "job":
            path = f"/api/v1/publishing/{args.job_id}" if args.publishing else f"/api/v1/render-jobs/{args.job_id}"
            print(json.dumps(client.get(path).json(), indent=2, default=str))
    finally:
        client.close()
    return 0


if __name__ == "__main__":
    sys.exit(_main())