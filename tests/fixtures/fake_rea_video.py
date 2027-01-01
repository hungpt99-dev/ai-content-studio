#!/usr/bin/env python3
"""Fake rea-video: only implements ``decompose`` (and ``--help``) and records argv.

It never accepts or invokes a plan/remake subcommand, so tests can prove the
pipeline stays analysis-only.
"""
from __future__ import annotations

import json
import os
import sys
from pathlib import Path

FORBIDDEN = {"remake", "remake-plan", "remake-run", "capsule-draft", "capsule", "plan", "assemble", "code-remake", "drive"}
args = sys.argv[1:]

if "--help" in args:
    print("usage: fake-rea-video decompose VIDEO -o DIR [--lang LANG]")
    raise SystemExit(0)

assert args and args[0] == "decompose", f"unexpected subcommand: {args[:1]}"
assert not (FORBIDDEN & set(args)), f"refused non-analysis subcommand: {args}"
argv_path = os.environ.get("FIXTURE_ARGV")
if argv_path:
    Path(argv_path).write_text(json.dumps(args), encoding="utf-8")

out = Path(args[args.index("-o") + 1])
out.mkdir(parents=True, exist_ok=True)
breakdown = json.loads(Path(os.environ["FIXTURE_BREAKDOWN"]).read_text(encoding="utf-8"))
(out / "breakdown.json").write_text(json.dumps(breakdown), encoding="utf-8")
print(json.dumps({"out": str(out), "verdict": "fixture", "shots": 2}))