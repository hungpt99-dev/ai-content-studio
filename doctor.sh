#!/usr/bin/env bash
# doctor.sh - read-only health/diagnostic report for an installed stack.
set -uo pipefail
set +e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"

load_install_env
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"
FAILS=0
WARNS=0
pass() { printf 'PASS  %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*"; FAILS=$((FAILS + 1)); }
warn() { printf 'WARN  %s\n' "$*"; WARNS=$((WARNS + 1)); }

printf 'AI Content Studio doctor\n'
printf '=======================\n'
printf 'Profile:  %s\n' "${PROFILE:-unknown}"
printf 'App URL:  http://127.0.0.1:%s\n' "${APP_PORT:-8080}"
printf 'Data:     %s\n\n' "$AI_STUDIO_DATA_DIR"

[[ -f "$INSTALL_ENV" ]] && pass "install state exists" || fail "install state missing: $INSTALL_ENV"
[[ -f "$ENV_FILE" ]] && pass ".env exists" || fail ".env missing: $ENV_FILE"
if [[ -f "$ENV_FILE" ]]; then
  mode="$(stat -c '%a' "$ENV_FILE" 2>/dev/null || echo '?')"
  [[ "$mode" == "600" ]] && pass ".env mode 600" || warn ".env mode is $mode (expected 600)"
fi

preflight="$("$SCRIPT_DIR/deploy/scripts/check-requirements.sh" --data-dir "$AI_STUDIO_DATA_DIR" --skip-ports 2>&1)" && {
  printf '%s\n' "$preflight"
  pass "preflight checks"
} || {
  printf '%s\n' "$preflight"
  fail "preflight checks"
}

if docker image inspect "ai-studio-studio-api:${IMAGE_TAG:-latest}" >/dev/null 2>&1; then
  pass "studio-api image present"
else
  fail "studio-api image missing"
fi
if [[ "${RENDERER_MODE:-demo}" == "demo" ]]; then
  if docker image inspect "ai-studio-renderer:${IMAGE_TAG:-latest}" >/dev/null 2>&1; then
    pass "demo renderer image present"
  else
    fail "demo renderer image missing"
  fi
fi

printf '\nContainers:\n'
compose ps --format 'table {{.Name}}\t{{.Image}}\t{{.Status}}' 2>/dev/null || true

lc_health_args
if "$APP_DIR/deploy/scripts/health-check.sh" "${LC_HEALTH_ARGS[@]}" >/tmp/ai-studio-doctor-health.$$ 2>&1; then
  pass "service health"
  cat /tmp/ai-studio-doctor-health.$$
else
  fail "service health"
  cat /tmp/ai-studio-doctor-health.$$
fi
rm -f /tmp/ai-studio-doctor-health.$$

if [[ "${POSTGRES_MODE:-bundle}" == "bundle" ]]; then
  if [[ -d "$AI_STUDIO_DATA_DIR/postgres" ]]; then
    pass "bundled PostgreSQL data directory"
  else
    warn "PostgreSQL data is in the Compose volume; the service health check covers it"
  fi
fi
if [[ "${N8N_MODE:-bundle}" == "bundle" ]]; then
  [[ -d "${AI_STUDIO_N8N_DATA_DIR:-$AI_STUDIO_DATA_DIR/n8n}" ]] && pass "bundled n8n data" || fail "bundled n8n data missing"
fi
[[ -d "$AI_STUDIO_DATA_DIR/media" ]] && pass "media directory" || fail "media directory missing"
[[ -d "$AI_STUDIO_DATA_DIR/renders" ]] && pass "renders directory" || fail "renders directory missing"

backups=0
if [[ -d "$AI_STUDIO_DATA_DIR/backups" ]]; then
  backups="$(find "$AI_STUDIO_DATA_DIR/backups" -mindepth 1 -maxdepth 1 -type d 2>/dev/null | wc -l)"
fi
printf 'INFO  backups available: %s\n' "$backups"

printf '\nSummary: %s failure(s), %s warning(s).\n' "$FAILS" "$WARNS"
(( FAILS == 0 )) || exit 1
printf 'Doctor: OK\n'