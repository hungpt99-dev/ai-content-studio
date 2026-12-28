#!/usr/bin/env bash
# Restart the stack in place: stop (preserves data) then start.
set -euo pipefail
cd "$(dirname "$0")"
./stop.sh
./start.sh
