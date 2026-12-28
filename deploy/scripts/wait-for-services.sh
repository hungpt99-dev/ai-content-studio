#!/usr/bin/env bash
# Wait for the compose services that are actually running to be healthy, then
# optionally wait for the app's /api/health endpoint.
#
# Usage: wait-for-services.sh [--timeout SECONDS] [--service NAME]...
#                             [--app-url URL] [--allow-degraded] [--quiet]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

TIMEOUT=180
QUIET=0
ALLOW_DEGRADED=0
APP_URL=""
SERVICES=()

usage() {
  cat <<'EOF'
Usage: wait-for-services.sh [options]

Waits for running compose services to report healthy and, when --app-url is
given, for the app health endpoint to return status ok (or degraded when
--allow-degraded is set).

Options:
  --timeout SECONDS     Overall wait timeout (default: 180)
  --service NAME        Service to wait for (repeatable; default: all running)
  --app-url URL         App health URL to wait for
  --allow-degraded      Accept HTTP 200 with status degraded (pre-seed startup)
  --quiet               Only print the final result line
  -h, --help            Show this help
EOF
}

while (( $# > 0 )); do
  case "$1" in
    --timeout) TIMEOUT="${2:?--timeout requires a value}"; shift 2 ;;
    --service) SERVICES+=("${2:?--service requires a value}"); shift 2 ;;
    --app-url) APP_URL="${2:?--app-url requires a URL}"; shift 2 ;;
    --allow-degraded) ALLOW_DEGRADED=1; shift ;;
    --quiet) QUIET=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

(( TIMEOUT > 0 )) || die "--timeout must be positive"
load_install_env

if (( ${#SERVICES[@]} == 0 )); then
  mapfile -t SERVICES < <(compose ps --services --filter status=running 2>/dev/null || true)
fi
(( ${#SERVICES[@]} > 0 )) || die "no running compose services; run install.sh or start.sh first"

deadline=$(( $(date +%s) + TIMEOUT ))
for service in "${SERVICES[@]}"; do
  remaining=$(( deadline - $(date +%s) ))
  (( remaining > 0 )) || die "timed out after ${TIMEOUT}s waiting for services"
  wait_container_healthy "$service" "$remaining"
done

if [[ -n "$APP_URL" ]]; then
  remaining=$(( deadline - $(date +%s) ))
  (( remaining > 0 )) || die "timed out after ${TIMEOUT}s waiting for the app"
  while (( $(date +%s) < deadline )); do
    body="$(curl -fsS --max-time 3 "$APP_URL/api/health" 2>/dev/null || true)"
    if grep -q '"status":"ok"' <<<"$body"; then
      (( QUIET )) || ok "app health is ok ($APP_URL/api/health)"
      exit 0
    fi
    if (( ALLOW_DEGRADED )) && grep -q '"status":"degraded"' <<<"$body"; then
      (( QUIET )) || warn "app health is degraded (pre-seed or external dependency missing): $body"
      exit 0
    fi
    sleep 2
  done
  die "timed out waiting for app health at $APP_URL/api/health (last response: ${body:-<none>})"
fi

(( QUIET )) || ok "all requested services are healthy"
exit 0