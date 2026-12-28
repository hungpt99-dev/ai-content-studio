#!/usr/bin/env bash
# Check the running stack: app health, bundled Postgres/n8n/renderer, and
# optionally external renderer/n8n URLs and the Caddy TLS endpoint.
#
# Usage: health-check.sh [--app-url URL] [--renderer-url URL] [--n8n-url URL]
#                       [--allow-degraded] [--quiet]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

APP_URL=""
RENDERER_URL=""
N8N_URL=""
ALLOW_DEGRADED=0
QUIET=0

usage() {
  cat <<'EOF'
Usage: health-check.sh [options]

Checks the app /api/health endpoint and any bundled services reported by
.install.env. Optionally checks external renderer/n8n URLs and the Caddy
production endpoint.

Options:
  --app-url URL          Base URL of the app (default: http://127.0.0.1:APP_PORT)
  --renderer-url URL     External renderer health URL (optional)
  --n8n-url URL          External n8n health URL (optional)
  --allow-degraded       Accept a degraded app status (not recommended for install completion)
  --quiet                Print only failures and the final result
  -h, --help             Show this help
EOF
}

while (( $# > 0 )); do
  case "$1" in
    --app-url) APP_URL="${2:?--app-url requires a URL}"; shift 2 ;;
    --renderer-url) RENDERER_URL="${2:?--renderer-url requires a URL}"; shift 2 ;;
    --n8n-url) N8N_URL="${2:?--n8n-url requires a URL}"; shift 2 ;;
    --allow-degraded) ALLOW_DEGRADED=1; shift ;;
    --quiet) QUIET=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

load_install_env
: "${APP_PORT:=8080}"
: "${N8N_PORT:=5678}"
: "${POSTGRES_MODE:=bundle}"
: "${N8N_MODE:=bundle}"
: "${RENDERER_MODE:=demo}"
: "${PRODUCTION_MODE:=0}"
: "${DOMAIN:=}"
: "${CADDY_HTTPS_PORT:=443}"
: "${CADDY_HTTP_PORT:=80}"
APP_URL="${APP_URL:-http://127.0.0.1:${APP_PORT}}"

failures=0
passes=0
pass() { passes=$((passes + 1)); (( QUIET )) || printf 'PASS  %s\n' "$*"; }
fail() { failures=$((failures + 1)); printf 'FAIL  %s\n' "$*"; }
warnline() { (( QUIET )) || printf 'WARN  %s\n' "$*"; }

check_app() {
  local body
  body="$(curl -fsS --max-time 5 "$APP_URL/api/health" 2>/dev/null || true)"
  if [[ -z "$body" ]]; then
    fail "app health endpoint unreachable: $APP_URL/api/health"
    return
  fi
  if grep -q '"status":"ok"' <<<"$body" && grep -q '"database":"up"' <<<"$body"; then
    pass "app health ok (users/projects: $(grep -o '"users":[0-9]*' <<<"$body" | head -1 | cut -d: -f2)/$(grep -o '"projects":[0-9]*' <<<"$body" | head -1 | cut -d: -f2))"
    if grep -q '"renderer":"unconfigured"' <<<"$body"; then
      warnline "app reports the renders directory is unconfigured"
    fi
  elif (( ALLOW_DEGRADED )) && grep -q '"status":"degraded"' <<<"$body"; then
    warnline "app health degraded (allowed for this check): $body"
  else
    fail "app health not ok: $body"
  fi
}

check_app

if [[ "$POSTGRES_MODE" == "bundle" ]] && compose ps --services --filter status=running 2>/dev/null | grep -qx postgres; then
  if compose exec -T postgres pg_isready -U studio -d n8n_content >/dev/null 2>&1; then
    pass "bundled PostgreSQL is ready"
  else
    fail "bundled PostgreSQL is not ready"
  fi
else
  (( QUIET )) || printf 'SKIP  bundled PostgreSQL check (mode=%s)\n' "$POSTGRES_MODE"
fi

if [[ "$N8N_MODE" == "bundle" ]] && compose ps --services --filter status=running 2>/dev/null | grep -qx n8n; then
  if compose exec -T n8n node -e "fetch('http://127.0.0.1:5678/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))" >/dev/null 2>&1; then
    pass "bundled n8n is healthy"
  else
    fail "bundled n8n is not healthy"
  fi
else
  (( QUIET )) || printf 'SKIP  bundled n8n check (mode=%s)\n' "$N8N_MODE"
fi

if [[ "$RENDERER_MODE" == "demo" ]] && compose ps --services --filter status=running 2>/dev/null | grep -qx renderer; then
  if compose exec -T renderer python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=5)" >/dev/null 2>&1; then
    pass "bundled demo renderer is healthy"
  else
    fail "bundled demo renderer is not healthy"
  fi
else
  (( QUIET )) || printf 'SKIP  bundled renderer check (mode=%s)\n' "$RENDERER_MODE"
fi

if [[ -n "$RENDERER_URL" ]]; then
  RENDERER_AUTH=()
  if [[ -n "${RENDERER_TOKEN:-}" ]]; then RENDERER_AUTH=(-H "Authorization: Bearer $RENDERER_TOKEN"); fi
  if curl -fsS --max-time 5 "${RENDERER_AUTH[@]}" "$RENDERER_URL/healthz" 2>/dev/null | grep -q '"status":"ok"'; then
    pass "external renderer is healthy: $RENDERER_URL"
  else
    fail "external renderer is not healthy: $RENDERER_URL/healthz"
  fi
fi

if [[ -n "$N8N_URL" ]]; then
  if curl -fsS --max-time 5 "$N8N_URL/healthz" 2>/dev/null | grep -q '"status":"ok"'; then
    pass "external n8n is healthy: $N8N_URL"
  else
    fail "external n8n is not healthy: $N8N_URL/healthz"
  fi
fi

if [[ "$PRODUCTION_MODE" == "1" ]] && compose ps --services --filter status=running 2>/dev/null | grep -qx caddy; then
  if [[ -n "$DOMAIN" ]]; then
    if curl -kfsS --max-time 8 --resolve "$DOMAIN:$CADDY_HTTPS_PORT:127.0.0.1" "https://$DOMAIN:$CADDY_HTTPS_PORT/api/health" 2>/dev/null | grep -q '"status":"ok"'; then
      pass "Caddy HTTPS endpoint is healthy: https://$DOMAIN:$CADDY_HTTPS_PORT"
    else
      fail "Caddy HTTPS endpoint is not healthy (DOMAIN=$DOMAIN port=$CADDY_HTTPS_PORT); check certificates/ACME and logs"
    fi
  else
    fail "Production profile has no DOMAIN set"
  fi
else
  (( QUIET )) || printf 'SKIP  Caddy check (production mode=%s)\n' "$PRODUCTION_MODE"
fi

printf '%s\n' '----------'
if (( failures > 0 )); then
  printf 'RESULT: %d failure(s), %d check(s) passed.\n' "$failures" "$passes"
  exit 1
fi
printf 'RESULT: OK (%d check(s) passed).\n' "$passes"
exit 0