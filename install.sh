#!/usr/bin/env bash
# AI Content Studio installer.
#
#   ./install.sh                     # Quick Install, non-interactive defaults
#   ./install.sh --interactive       # prompt for profile/topology
#   ./install.sh --profile production --domain example.com --email admin@example.com
#   ./install.sh --profile external \
#     --database-url 'postgresql+psycopg://...' \
#     --n8n-url 'http://n8n.example:5678' \
#     --renderer-url 'http://renderer.example:8080'
#
# The installer never overwrites an existing .env. It reuses the topology in
# .install.env on reruns and only starts/verifies what is already configured.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"

PROFILE="quick"
APP_PORT="8080"
BIND_ADDR="0.0.0.0"
DOMAIN=""
ACME_EMAIL=""
DATA_DIR=""
POSTGRES_MODE=""
N8N_MODE=""
RENDERER_MODE=""
DATABASE_URL=""
N8N_URL=""
RENDERER_URL=""
N8N_PORT=""
CADDY_HTTP_PORT=""
CADDY_HTTPS_PORT=""
N8N_DATA_DIR=""
RENDERS_HOST_DIR=""
TOKEN_HOST_DIR=""
RENDERER_TOKEN_FILE=""
INTERACTIVE=0
NO_SEED=0
CLI_SET_PROFILE=0
CLI_SET_PORT=0
CLI_SET_BIND=0
CLI_SET_DOMAIN=0
CLI_SET_DATA=0
CLI_SET_PG_MODE=0
CLI_SET_N8N_MODE=0
CLI_SET_RENDERER_MODE=0
CLI_SET_N8N_PORT=0
CLI_SET_CADDY_HTTP=0
CLI_SET_CADDY_HTTPS=0
CLI_SET_DB_URL=0
CLI_SET_N8N_URL=0
CLI_SET_RENDERER_URL=0
CLI_SET_N8N_DATA=0
CLI_SET_RENDERS_DIR=0
CLI_SET_TOKEN_FILE=0
WAIT_TIMEOUT="${AI_STUDIO_WAIT_TIMEOUT:-180}"
IMAGE_TAG="${AI_STUDIO_IMAGE_TAG:-latest}"

usage() {
  cat <<'EOF'
AI Content Studio installer

Usage:
  ./install.sh [options]

Profiles:
  --profile quick         Bundled Postgres/n8n + bundled demo renderer (default)
  --profile production    Bundled Postgres/n8n + Caddy HTTPS + external renderer
  --profile external      Use existing PostgreSQL/n8n/Renderer (app only unless a proxy is requested)

Options:
  --app-port PORT         Host port for the web app (default: 8080)
  --bind ADDR             Bind address for the app (default: 0.0.0.0; production: 127.0.0.1)
  --domain DOMAIN         Public domain (required for production unless --interactive)
  --email EMAIL           ACME contact email (optional, recorded in .install.env)
  --data-dir DIR          Persistent data directory (default: /var/lib/ai-studio as root)
  --postgres bundle|external
  --n8n bundle|external
  --renderer demo|external
  --database-url URL     SQLAlchemy/psycopg PostgreSQL URL (external mode)
  --n8n-url URL          External n8n base URL (external mode)
  --renderer-url URL     External renderer base URL (external mode)
  --n8n-data-dir DIR      Host directory containing the external n8n database.sqlite
  --renders-dir DIR      Host directory the renderer writes to (shared with the app)
  --renderer-token-file FILE
                         Host file containing the renderer bearer token
  --interactive           Prompt for profile/topology (requires a TTY)
  --min-disk-gb          Minimum free disk for the data dir (default 10)
  --min-ram-mb           Minimum available RAM (default 2048)
  --no-seed              Skip demo seed when the database has no users
  --noninteractive, --yes
                         Explicitly non-interactive (default when no TTY)
  -h, --help             Show this help

Environment overrides:
  AI_STUDIO_WAIT_TIMEOUT     Health wait seconds (default 180)
  AI_STUDIO_IMAGE_TAG        Image tag (default latest)

Secrets are generated into the data directory and .env (mode 600). Existing
.env/.install.env files are never overwritten. Rerunning install.sh verifies
and repairs the existing installation instead of resetting it.
EOF
}

MIN_DISK_GB="${MIN_DISK_GB:-10}"
MIN_RAM_MB="${MIN_RAM_MB:-2048}"

while (( $# > 0 )); do
  case "$1" in
    --profile) PROFILE="${2:?--profile requires a value}"; CLI_SET_PROFILE=1; shift 2 ;;
    --app-port|--port) APP_PORT="${2:?--app-port requires a value}"; CLI_SET_PORT=1; shift 2 ;;
    --bind) BIND_ADDR="${2:?--bind requires a value}"; CLI_SET_BIND=1; shift 2 ;;
    --domain) DOMAIN="${2:?--domain requires a value}"; CLI_SET_DOMAIN=1; shift 2 ;;
    --email) ACME_EMAIL="${2:?--email requires a value}"; shift 2 ;;
    --data-dir) DATA_DIR="${2:?--data-dir requires a value}"; CLI_SET_DATA=1; shift 2 ;;
    --postgres|--postgres-mode) POSTGRES_MODE="${2:?requires bundle|external}"; CLI_SET_PG_MODE=1; shift 2 ;;
    --n8n|--n8n-mode) N8N_MODE="${2:?requires bundle|external}"; CLI_SET_N8N_MODE=1; shift 2 ;;
    --renderer|--renderer-mode) RENDERER_MODE="${2:?requires demo|external}"; CLI_SET_RENDERER_MODE=1; shift 2 ;;
    --database-url) DATABASE_URL="${2:?--database-url requires a URL}"; CLI_SET_DB_URL=1; shift 2 ;;
    --n8n-url) N8N_URL="${2:?--n8n-url requires a URL}"; CLI_SET_N8N_URL=1; shift 2 ;;
    --renderer-url) RENDERER_URL="${2:?--renderer-url requires a URL}"; CLI_SET_RENDERER_URL=1; shift 2 ;;
    --n8n-port) N8N_PORT="${2:?--n8n-port requires a value}"; CLI_SET_N8N_PORT=1; shift 2 ;;
    --caddy-http-port) CADDY_HTTP_PORT="${2:?--caddy-http-port requires a value}"; CLI_SET_CADDY_HTTP=1; shift 2 ;;
    --caddy-https-port) CADDY_HTTPS_PORT="${2:?--caddy-https-port requires a value}"; CLI_SET_CADDY_HTTPS=1; shift 2 ;;
    --n8n-data-dir) N8N_DATA_DIR="${2:?--n8n-data-dir requires a path}"; CLI_SET_N8N_DATA=1; shift 2 ;;
    --renders-dir) RENDERS_HOST_DIR="${2:?--renders-dir requires a path}"; CLI_SET_RENDERS_DIR=1; shift 2 ;;
    --renderer-token-file) RENDERER_TOKEN_FILE="${2:?--renderer-token-file requires a path}"; CLI_SET_TOKEN_FILE=1; shift 2 ;;
    --interactive) INTERACTIVE=1; shift ;;
    --min-disk-gb) MIN_DISK_GB="${2:?--min-disk-gb requires a value}"; shift 2 ;;
    --min-ram-mb) MIN_RAM_MB="${2:?--min-ram-mb requires a value}"; shift 2 ;;
    --no-seed) NO_SEED=1; shift ;;
    --noninteractive|--yes) INTERACTIVE=0; shift ;;
    -h|--help) usage; exit 0 ;;
    --version) printf 'ai-content-studio installer 1.0\n'; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

# ---------------------------------------------------------------------------
# Small state readers (available before the existing-install branch)
# ---------------------------------------------------------------------------
state_get() {
  local key="$1" value
  [[ -f "$INSTALL_ENV" ]] || return 0
  value="$(set -a; source "$INSTALL_ENV"; printf '%s' "${!key-}")"
  value="${value%\"}"
  value="${value#\"}"
  printf '%s' "$value"
}

env_get() {
  local key="$1"
  grep -E "^${key}=" "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true
}

# ---------------------------------------------------------------------------
# Fresh vs existing installation
# ---------------------------------------------------------------------------
if [[ -f "$INSTALL_ENV" || -f "$ENV_FILE" ]]; then
  [[ -f "$INSTALL_ENV" && -f "$ENV_FILE" ]] || die "partial installation found: both .env and .install.env are required. Refusing to overwrite either one. Restore the missing file or remove both only after backing up/stopping the stack."
  [[ "$CLI_SET_N8N_PORT" -eq 0 && "$CLI_SET_CADDY_HTTP" -eq 0 && "$CLI_SET_CADDY_HTTPS" -eq 0 ]] \
    || die "ports are fixed by .install.env for an existing installation; use a fresh install or edit the state after backing up."
  # Existing installation: the state file is authoritative. Explicit changes
  # are rejected rather than silently reconfiguring a running stack.
  cur_profile="$(state_get AI_STUDIO_PROFILE)"
  cur_port="$(state_get APP_PORT)"
  cur_bind="$(state_get BIND_ADDR)"
  cur_domain="$(state_get DOMAIN)"
  cur_data="$(state_get AI_STUDIO_DATA_DIR)"
  cur_pg="$(state_get POSTGRES_MODE)"
  cur_n8n="$(state_get N8N_MODE)"
  cur_render="$(state_get RENDERER_MODE)"
  [[ "$CLI_SET_PROFILE" -eq 0 || "$PROFILE" == "$cur_profile" ]] || die "existing installation profile is '$cur_profile'; refusing to change it with --profile '$PROFILE'. Use update.sh/backup.sh/restore.sh, or stop and back up before a reinstall."
  [[ "$CLI_SET_PORT" -eq 0 || "$APP_PORT" == "$cur_port" ]] || die "existing installation uses APP_PORT=$cur_port; refusing to change it with --app-port '$APP_PORT'."
  [[ "$CLI_SET_BIND" -eq 0 || "$BIND_ADDR" == "$cur_bind" ]] || die "existing installation binds to $cur_bind; refusing to change it with --bind '$BIND_ADDR'."
  [[ "$CLI_SET_DOMAIN" -eq 0 || "$DOMAIN" == "$cur_domain" ]] || die "existing installation DOMAIN is '$cur_domain'; refusing to change it with --domain '$DOMAIN'."
  [[ "$CLI_SET_DATA" -eq 0 || "$DATA_DIR" == "$cur_data" ]] || die "existing installation data dir is '$cur_data'; refusing to change it with --data-dir '$DATA_DIR'."
  [[ "$CLI_SET_PG_MODE" -eq 0 || "$POSTGRES_MODE" == "$cur_pg" ]] || die "existing installation uses POSTGRES_MODE=$cur_pg; refusing to change it."
  [[ "$CLI_SET_N8N_MODE" -eq 0 || "$N8N_MODE" == "$cur_n8n" ]] || die "existing installation uses N8N_MODE=$cur_n8n; refusing to change it."
  [[ "$CLI_SET_RENDERER_MODE" -eq 0 || "$RENDERER_MODE" == "$cur_render" ]] || die "existing installation uses RENDERER_MODE=$cur_render; refusing to change it."
  [[ "$CLI_SET_DB_URL" -eq 0 || "$DATABASE_URL" == "$(env_get DATABASE_URL)" ]] || die "existing installation DATABASE_URL is managed in .env; refusing to override it."
  [[ "$CLI_SET_N8N_URL" -eq 0 || "$N8N_URL" == "$(env_get N8N_BASE_URL)" ]] || die "existing installation N8N_URL is managed in .env; refusing to override it."
  [[ "$CLI_SET_RENDERER_URL" -eq 0 || "$RENDERER_URL" == "$(env_get RENDERER_URL)" ]] || die "existing installation RENDERER_URL is managed in .env; refusing to override it."
  [[ "$CLI_SET_N8N_DATA" -eq 0 || "$N8N_DATA_DIR" == "$(state_get AI_STUDIO_N8N_DATA_DIR)" ]] || die "existing installation n8n data dir is managed by .install.env; refusing to override it."
  [[ "$CLI_SET_RENDERS_DIR" -eq 0 || "$RENDERS_HOST_DIR" == "$(state_get AI_STUDIO_RENDERS_DIR)" ]] || die "existing installation renders dir is managed by .install.env; refusing to override it."
  [[ "$CLI_SET_TOKEN_FILE" -eq 0 || "$RENDERER_TOKEN_FILE" == "$(state_get AI_STUDIO_TOKEN_DIR)/token" ]] || die "existing installation renderer token path is managed by .install.env; refusing to override it."

  PROFILE="$cur_profile"
  APP_PORT="$cur_port"
  BIND_ADDR="$cur_bind"
  DOMAIN="$cur_domain"
  DATA_DIR="$cur_data"
  POSTGRES_MODE="$cur_pg"
  N8N_MODE="$cur_n8n"
  RENDERER_MODE="$cur_render"
  N8N_DATA_DIR="$(state_get AI_STUDIO_N8N_DATA_DIR)"
  RENDERS_HOST_DIR="$(state_get AI_STUDIO_RENDERS_DIR)"
  TOKEN_HOST_DIR="$(state_get AI_STUDIO_TOKEN_DIR)"
  N8N_PORT="$(state_get N8N_PORT)"
  CADDY_HTTP_PORT="$(state_get CADDY_HTTP_PORT)"
  CADDY_HTTPS_PORT="$(state_get CADDY_HTTPS_PORT)"
  PRODUCTION_MODE="$(state_get PRODUCTION_MODE)"
  AI_STUDIO_NETWORK="$(state_get AI_STUDIO_NETWORK)"
  IMAGE_TAG="$(state_get IMAGE_TAG)"
  DATABASE_URL="$(env_get DATABASE_URL)"
  N8N_URL="$(env_get N8N_BASE_URL)"
  RENDERER_URL="$(env_get RENDERER_URL)"
  EXISTING=1
  export COMPOSE_PROJECT_NAME="$(state_get COMPOSE_PROJECT_NAME)"
  export AI_STUDIO_DATA_DIR="$DATA_DIR"
  export AI_STUDIO_N8N_DATA_DIR="$N8N_DATA_DIR"
  export AI_STUDIO_RENDERS_DIR="$RENDERS_HOST_DIR"
  export AI_STUDIO_TOKEN_DIR="$TOKEN_HOST_DIR"
  export AI_STUDIO_NETWORK="$AI_STUDIO_NETWORK"
  export APP_PORT BIND_ADDR DOMAIN ACME_EMAIL PRODUCTION_MODE
  export POSTGRES_MODE N8N_MODE RENDERER_MODE N8N_PORT CADDY_HTTP_PORT CADDY_HTTPS_PORT
  export IMAGE_TAG
else
  EXISTING=0
  if [[ -z "$POSTGRES_MODE" ]]; then
    if [[ "$PROFILE" == "external" ]]; then POSTGRES_MODE="external"; else POSTGRES_MODE="bundle"; fi
  fi
  if [[ -z "$N8N_MODE" ]]; then
    if [[ "$PROFILE" == "external" ]]; then N8N_MODE="external"; else N8N_MODE="bundle"; fi
  fi
  if [[ -z "$RENDERER_MODE" ]]; then
    if [[ "$PROFILE" == "production" ]]; then RENDERER_MODE="external"; else RENDERER_MODE="demo"; fi
  fi
  if [[ "$PROFILE" == "production" && -z "$DOMAIN" ]]; then
    die "production requires --domain example.com (or use --interactive). Quick Install does not use Caddy/HTTPS."
  fi
  if [[ "$PROFILE" == "external" && "$POSTGRES_MODE" == "external" && -z "$DATABASE_URL" ]]; then
    die "external PostgreSQL requires --database-url 'postgresql+psycopg://user:pass@host:5432/dbname?options=-csearch_path%3Dstudio'."
  fi
  if [[ "$N8N_MODE" == "external" && -z "$N8N_URL" ]]; then
    die "external n8n requires --n8n-url 'http://host:5678' (the base URL, without /webhook)."
  fi
  if [[ "$RENDERER_MODE" == "external" && -z "$RENDERER_URL" ]]; then
    die "external renderer requires --renderer-url 'http://host:8080'."
  fi
  if [[ "$PROFILE" == "production" && "$RENDERER_MODE" == "external" && -z "$RENDERER_URL" ]]; then
    die "production with an external renderer requires --renderer-url."
  fi
  if [[ "$N8N_MODE" == "external" && -z "$N8N_DATA_DIR" ]]; then
    N8N_DATA_DIR="$DATA_DIR/n8n"
  fi
  if [[ "$RENDERER_MODE" == "external" && -z "$RENDERS_HOST_DIR" ]]; then
    RENDERS_HOST_DIR="$DATA_DIR/renders"
  fi
  if [[ -z "$TOKEN_HOST_DIR" ]]; then
    TOKEN_HOST_DIR="$DATA_DIR/renderer"
  fi
  if [[ -z "$N8N_PORT" ]]; then N8N_PORT="5678"; fi
  if [[ -z "$CADDY_HTTP_PORT" ]]; then CADDY_HTTP_PORT="80"; fi
  if [[ -z "$CADDY_HTTPS_PORT" ]]; then CADDY_HTTPS_PORT="443"; fi
  if [[ "$PROFILE" == "production" ]]; then
    BIND_ADDR="127.0.0.1"
    PRODUCTION_MODE=1
  else
    PRODUCTION_MODE=0
  fi
  if [[ "$PROFILE" == "external" && -n "$DOMAIN" ]]; then
    PRODUCTION_MODE=1
  fi
fi

# Normalise data dir and modes.
if [[ -z "$DATA_DIR" ]]; then
  if [[ "$(id -u)" -eq 0 ]]; then DATA_DIR="/var/lib/ai-studio"; else DATA_DIR="$HOME/.local/share/ai-studio"; fi
fi
case "$DATA_DIR" in
  /*) ;;
  *) DATA_DIR="$APP_DIR/$DATA_DIR" ;;
esac
mkdir -p "$DATA_DIR"
DATA_DIR="$(cd "$DATA_DIR" && pwd)"
if [[ -z "$N8N_DATA_DIR" ]]; then N8N_DATA_DIR="$DATA_DIR/n8n"; fi
if [[ -z "$RENDERS_HOST_DIR" ]]; then RENDERS_HOST_DIR="$DATA_DIR/renders"; fi
if [[ -z "$TOKEN_HOST_DIR" ]]; then TOKEN_HOST_DIR="$DATA_DIR/renderer"; fi
N8N_DATA_DIR="$(cd "$N8N_DATA_DIR" 2>/dev/null && pwd || { mkdir -p "$N8N_DATA_DIR"; cd "$N8N_DATA_DIR" && pwd; })"
RENDERS_HOST_DIR="$(cd "$RENDERS_HOST_DIR" 2>/dev/null && pwd || { mkdir -p "$RENDERS_HOST_DIR"; cd "$RENDERS_HOST_DIR" && pwd; })"
TOKEN_HOST_DIR="$(cd "$TOKEN_HOST_DIR" 2>/dev/null && pwd || { mkdir -p "$TOKEN_HOST_DIR"; cd "$TOKEN_HOST_DIR" && pwd; })"
N8N_PORT="${N8N_PORT:-5678}"
CADDY_HTTP_PORT="${CADDY_HTTP_PORT:-80}"
CADDY_HTTPS_PORT="${CADDY_HTTPS_PORT:-443}"
PRODUCTION_MODE="${PRODUCTION_MODE:-0}"
AI_STUDIO_NETWORK="${AI_STUDIO_NETWORK:-ai-studio-net}"

# Validate modes and URLs before writing any configuration.
case "$PROFILE" in quick|production|external) ;; *) die "invalid profile: $PROFILE (use quick, production or external)" ;; esac
case "$POSTGRES_MODE" in bundle|external) ;; *) die "invalid --postgres value: $POSTGRES_MODE" ;; esac
case "$N8N_MODE" in bundle|external) ;; *) die "invalid --n8n value: $N8N_MODE" ;; esac
case "$RENDERER_MODE" in demo|external) ;; *) die "invalid --renderer value: $RENDERER_MODE" ;; esac
[[ "$APP_PORT" =~ ^[0-9]+$ ]] && (( APP_PORT >= 1 && APP_PORT <= 65535 )) || die "invalid --app-port: $APP_PORT"
[[ "$N8N_PORT" =~ ^[0-9]+$ ]] && (( N8N_PORT >= 1 && N8N_PORT <= 65535 )) || die "invalid n8n port: $N8N_PORT"
[[ "$CADDY_HTTP_PORT" =~ ^[0-9]+$ ]] && (( CADDY_HTTP_PORT >= 1 && CADDY_HTTP_PORT <= 65535 )) || die "invalid Caddy HTTP port: $CADDY_HTTP_PORT"
[[ "$CADDY_HTTPS_PORT" =~ ^[0-9]+$ ]] && (( CADDY_HTTPS_PORT >= 1 && CADDY_HTTPS_PORT <= 65535 )) || die "invalid Caddy HTTPS port: $CADDY_HTTPS_PORT"

normalize_postgres_url() {
  local url="$1"
  if [[ "$url" =~ ^postgres:// ]]; then
    url="postgresql+psycopg://${url#postgres://}"
  elif [[ "$url" =~ ^postgresql:// ]]; then
    url="postgresql+psycopg://${url#postgresql://}"
  fi
  if [[ ! "$url" =~ ^postgresql\+psycopg:// ]]; then
    die "DATABASE_URL must be a SQLAlchemy psycopg URL: postgresql+psycopg://user:pass@host:5432/dbname?options=-csearch_path%3Dstudio"
  fi
  printf '%s' "$url"
}
if [[ "$POSTGRES_MODE" == "external" && -n "$DATABASE_URL" ]]; then
  DATABASE_URL="$(normalize_postgres_url "$DATABASE_URL")"
fi
if [[ "$N8N_MODE" == "external" && -n "$N8N_URL" ]]; then
  [[ "$N8N_URL" =~ ^https?:// ]] || die "--n8n-url must start with http:// or https://"
  N8N_URL="${N8N_URL%/}"
fi
if [[ "$RENDERER_MODE" == "external" && -n "$RENDERER_URL" ]]; then
  [[ "$RENDERER_URL" =~ ^https?:// ]] || die "--renderer-url must start with http:// or https://"
  RENDERER_URL="${RENDERER_URL%/}"
fi
if [[ -n "$DOMAIN" && "$DOMAIN" != *:* ]]; then
  [[ "$DOMAIN" =~ ^[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?(\.[A-Za-z0-9]([A-Za-z0-9-]*[A-Za-z0-9])?)+$ || "$DOMAIN" == "localhost" ]] \
    || die "invalid --domain: $DOMAIN (use a DNS name or localhost for local testing)"
fi
if [[ -n "$ACME_EMAIL" && "$ACME_EMAIL" != *@* ]]; then
  die "invalid --email: $ACME_EMAIL"
fi

# ---------------------------------------------------------------------------
# Helpers shared by the fresh and existing paths
# ---------------------------------------------------------------------------
state_get() {
  local key="$1" value
  [[ -f "$INSTALL_ENV" ]] || return 0
  value="$(set -a; source "$INSTALL_ENV"; printf '%s' "${!key-}")"
  value="${value%\"}"
  value="${value#\"}"
  printf '%s' "$value"
}

env_get() {
  local key="$1"
  grep -E "^${key}=" "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true
}

write_state() {
  local tmp="$INSTALL_ENV.tmp.$$"
  {
    printf 'COMPOSE_PROJECT_NAME=%s\n' "${COMPOSE_PROJECT_NAME:-ai-studio}"
    printf 'AI_STUDIO_PROFILE=%s\n' "$PROFILE"
    printf 'AI_STUDIO_DATA_DIR="%s"\n' "$DATA_DIR"
    printf 'APP_PORT=%s\n' "$APP_PORT"
    printf 'BIND_ADDR=%s\n' "$BIND_ADDR"
    printf 'DOMAIN="%s"\n' "$DOMAIN"
    printf 'ACME_EMAIL="%s"\n' "$ACME_EMAIL"
    printf 'POSTGRES_MODE=%s\n' "$POSTGRES_MODE"
    printf 'N8N_MODE=%s\n' "$N8N_MODE"
    printf 'RENDERER_MODE=%s\n' "$RENDERER_MODE"
    printf 'PRODUCTION_MODE=%s\n' "$PRODUCTION_MODE"
    printf 'N8N_PORT=%s\n' "$N8N_PORT"
    printf 'CADDY_HTTP_PORT=%s\n' "$CADDY_HTTP_PORT"
    printf 'CADDY_HTTPS_PORT=%s\n' "$CADDY_HTTPS_PORT"
    printf 'AI_STUDIO_NETWORK=%s\n' "$AI_STUDIO_NETWORK"
    printf 'AI_STUDIO_N8N_DATA_DIR="%s"\n' "$N8N_DATA_DIR"
    printf 'AI_STUDIO_RENDERS_DIR="%s"\n' "$RENDERS_HOST_DIR"
    printf 'AI_STUDIO_TOKEN_DIR="%s"\n' "$TOKEN_HOST_DIR"
    printf 'IMAGE_TAG=%s\n' "$IMAGE_TAG"
  } >"$tmp"
  chmod 644 "$tmp"
  mv -f "$tmp" "$INSTALL_ENV"
}

write_env() {
  local secrets="$DATA_DIR/secrets.env" token_value db_url n8n_url renderer_url origin
  if [[ ! -f "$secrets" ]]; then
    "$SCRIPT_DIR/deploy/scripts/generate-secrets.sh" --output "$secrets"
  else
    "$SCRIPT_DIR/deploy/scripts/generate-secrets.sh" --output "$secrets" --reuse >/dev/null
  fi
  local key
  for key in STUDIO_SECRET_KEY STUDIO_ENCRYPTION_KEY STUDIO_ADMIN_PASSWORD STUDIO_MANAGER_PASSWORD POSTGRES_PASSWORD N8N_ENCRYPTION_KEY RENDERER_TOKEN N8N_WEBHOOK_SECRET N8N_CALLBACK_SECRET; do
    grep -qE "^${key}=.+" "$secrets" || die "secrets file $secrets is missing $key; refusing to continue."
  done
  set -a
  # shellcheck disable=SC1090
  source "$secrets"
  set +a
  token_value="${RENDERER_TOKEN:-}"
  if [[ -n "$RENDERER_TOKEN_FILE" && -f "$RENDERER_TOKEN_FILE" ]]; then
    token_value="$(tr -d '\n' <"$RENDERER_TOKEN_FILE")"
  fi
  if [[ "$POSTGRES_MODE" == "bundle" ]]; then
    db_url="postgresql+psycopg://studio:${POSTGRES_PASSWORD}@postgres:5432/n8n_content?options=-csearch_path%3Dstudio"
  else
    db_url="$DATABASE_URL"
  fi
  if [[ "$N8N_MODE" == "bundle" ]]; then
    n8n_url="http://n8n:5678"
  else
    n8n_url="$N8N_URL"
  fi
  if [[ "$RENDERER_MODE" == "demo" ]]; then
    renderer_url="http://renderer:8080"
  else
    renderer_url="$RENDERER_URL"
  fi
  if [[ "$PRODUCTION_MODE" == "1" && -n "$DOMAIN" ]]; then
    if [[ "$CADDY_HTTPS_PORT" == "443" ]]; then origin="https://$DOMAIN"; else origin="https://$DOMAIN:$CADDY_HTTPS_PORT"; fi
  else
    origin="*"
  fi
  umask 077
  {
    printf '# Generated by install.sh. Do not commit this file. Mode 600.\n'
    printf 'STUDIO_SECRET_KEY=%s\n' "$STUDIO_SECRET_KEY"
    printf 'STUDIO_ENCRYPTION_KEY=%s\n' "$STUDIO_ENCRYPTION_KEY"
    printf 'STUDIO_ADMIN_PASSWORD=%s\n' "$STUDIO_ADMIN_PASSWORD"
    printf 'STUDIO_MANAGER_PASSWORD=%s\n' "$STUDIO_MANAGER_PASSWORD"
    printf 'POSTGRES_PASSWORD=%s\n' "$POSTGRES_PASSWORD"
    printf 'N8N_ENCRYPTION_KEY=%s\n' "$N8N_ENCRYPTION_KEY"
    printf 'RENDERER_TOKEN=%s\n' "$token_value"
    printf 'N8N_WEBHOOK_SECRET=%s\n' "$N8N_WEBHOOK_SECRET"
    printf 'N8N_CALLBACK_SECRET=%s\n' "$N8N_CALLBACK_SECRET"
    printf 'DATABASE_URL=%s\n' "$db_url"
    printf 'N8N_BASE_URL=%s\n' "$n8n_url"
    printf 'N8N_SQLITE=/var/lib/n8n/database.sqlite\n'
    printf 'RENDERER_URL=%s\n' "$renderer_url"
    printf 'RENDERER_TOKEN_FILE=/etc/top5-render/token\n'
    printf 'RENDERS_DIR=/opt/top5-render/renders\n'
    printf 'FRONTEND_DIST=/app/frontend/dist\n'
    printf 'AUTO_CREATE_TABLES=true\n'
    printf 'STUDIO_JWT_HOURS=12\n'
    printf 'STUDIO_ORIGIN=%s\n' "$origin"
    printf 'TZ=%s\n' "${TZ:-UTC}"
  } >"$ENV_FILE.tmp"
  chmod 600 "$ENV_FILE.tmp"
  mv -f "$ENV_FILE.tmp" "$ENV_FILE"
  # The renderer/app share this token file; the app reads it via
  # RENDERER_TOKEN_FILE and the bundled renderer validates it.
  if [[ "$RENDERER_MODE" == "demo" || ( "$RENDERER_MODE" == "external" && -z "$RENDERER_TOKEN_FILE" ) ]]; then
    printf '%s\n' "$token_value" >"$TOKEN_HOST_DIR/token"
    chmod 600 "$TOKEN_HOST_DIR/token"
  elif [[ -n "$RENDERER_TOKEN_FILE" ]]; then
    if [[ -e "$TOKEN_HOST_DIR/token" ]]; then
      die "refusing to overwrite existing renderer token: $TOKEN_HOST_DIR/token"
    fi
    cp "$RENDERER_TOKEN_FILE" "$TOKEN_HOST_DIR/token"
    chmod 600 "$TOKEN_HOST_DIR/token"
  fi
}

schema_users() {
"$ROOT/deploy/scripts/migrate-render-queue.sh" || true
  local output users
  output="$(
    compose run --rm --no-deps -T studio-api python - 2>&1 <<'PY'
from app.db import engine
from sqlalchemy import text, select, func
from app.models import Base, User

with engine.begin() as conn:
    conn.execute(text("CREATE SCHEMA IF NOT EXISTS studio"))
Base.metadata.create_all(bind=engine)
with engine.connect() as conn:
    print("USERS", conn.execute(select(func.count()).select_from(User)).scalar())
PY
  )" || die "schema migration failed:
$output

Recovery: this did not delete data. For bundled Postgres, inspect:
  docker compose -f deploy/compose.yml logs postgres
For external Postgres, ensure the database user can create schema 'studio'
(or pre-create it and grant privileges), then rerun install.sh."
  users="$(grep -E '^USERS [0-9]+$' <<<"$output" | tail -n1 | awk '{print $2}')"
  [[ -n "$users" ]] || die "could not determine the user count after schema migration:
$output"
  printf '%s' "$users"
}

run_schema_and_maybe_seed() {
  local users
  users="$(schema_users)"
  if (( users == 0 )); then
    if (( NO_SEED )); then
      warn "--no-seed set: database has no users/projects; the app will be degraded until you initialize it."
    else
      info "seeding demo data (org, admin/manager, workflow templates, projects)"
      compose run --rm --no-deps -T studio-api python -m app.seed
    fi
  else
    info "database already contains $users user(s); skipping demo seed"
  fi
}

wait_for_services() {
  "$SCRIPT_DIR/deploy/scripts/wait-for-services.sh" "$@"
}

ensure_images() {
  local force="${1:-0}"
  local app_tag="ai-studio-studio-api:${IMAGE_TAG}"
  local renderer_tag="ai-studio-renderer:${IMAGE_TAG}"
  local need_app=1 need_renderer=0
  if [[ "$force" != "1" ]] && docker image inspect "$app_tag" >/dev/null 2>&1; then
    need_app=0
  fi
  if [[ "$RENDERER_MODE" == "demo" ]]; then
    if [[ "$force" == "1" ]] || ! docker image inspect "$renderer_tag" >/dev/null 2>&1; then
      need_renderer=1
    fi
  fi
  if (( need_app )); then
    info "building studio-api image $app_tag"
    docker build -t "$app_tag" -f "$APP_DIR/Dockerfile" "$APP_DIR"
  fi
  if (( need_renderer )); then
    info "building demo renderer image $renderer_tag"
    docker build -t "$renderer_tag" "$APP_DIR/renderer"
  fi
}

ensure_token_file() {
  if [[ -f "$TOKEN_HOST_DIR/token" ]]; then
    return 0
  fi
  local token
  token="$(env_get RENDERER_TOKEN)"
  [[ -n "$token" ]] || die "renderer token is missing from .env and $TOKEN_HOST_DIR/token does not exist; refusing to invent a new token for an existing installation."
  printf '%s\n' "$token" >"$TOKEN_HOST_DIR/token"
  chmod 600 "$TOKEN_HOST_DIR/token"
  info "recreated missing renderer token file from .env (value unchanged)."
}

print_summary() {
  local public_url local_url n8n_display renderer_display database_display
  if [[ "$PRODUCTION_MODE" == "1" && -n "$DOMAIN" ]]; then
    if [[ "$CADDY_HTTPS_PORT" == "443" ]]; then public_url="https://$DOMAIN"; else public_url="https://$DOMAIN:$CADDY_HTTPS_PORT"; fi
  else
    public_url="http://127.0.0.1:${APP_PORT}"
  fi
  local_url="http://127.0.0.1:${APP_PORT}"
  if [[ "$N8N_MODE" == "bundle" ]]; then n8n_display="http://127.0.0.1:${N8N_PORT} (bundled)"; else n8n_display="${N8N_URL:-configured in .env}"; fi
  if [[ "$RENDERER_MODE" == "demo" ]]; then renderer_display="bundled demo renderer (internal; placeholder MP4s, not AI generation)"; else renderer_display="${RENDERER_URL:-configured in .env}"; fi
  if [[ "$POSTGRES_MODE" == "bundle" ]]; then database_display="bundled PostgreSQL (database n8n_content)"; else database_display="external PostgreSQL (credentials in .env)"; fi
  cat >&2 <<EOF

AI Content Studio $([[ "$EXISTING" == "1" ]] && echo "verified" || echo "installed")

Profile:           $PROFILE
App URL:           $public_url
Local app:         $local_url
PostgreSQL:        $database_display
n8n:               $n8n_display
Renderer:          $renderer_display
Data directory:    $DATA_DIR
.env:              $ENV_FILE (mode 600)
Install state:     $INSTALL_ENV

Fresh-install seed accounts (if this install ran the seed):
  admin@home.arpa / manager@home.arpa
Passwords are intentionally not printed. Read STUDIO_ADMIN_PASSWORD and
STUDIO_MANAGER_PASSWORD from .env with your own editor; keep the file private.

Operations:
  ./doctor.sh                 preflight/service/data health report
  ./update.sh                 update images/app, preserve data, verify health
  ./backup.sh                 database + media + config backup
  ./restore.sh BACKUP_DIR     restore from a backup (asks for confirmation)
  ./stop.sh / ./start.sh      stop/start containers (data preserved)
  ./uninstall.sh             stop/remove containers; preserves data by default

Logs: docker compose -f deploy/compose.yml logs --tail=200
EOF
}

# ---------------------------------------------------------------------------
# Existing install: verify/repair, never regenerate secrets or topology
# ---------------------------------------------------------------------------
if [[ "$EXISTING" -eq 1 ]]; then
  export COMPOSE_PROJECT_NAME="$(state_get COMPOSE_PROJECT_NAME)"
  export AI_STUDIO_DATA_DIR="$DATA_DIR"
  export AI_STUDIO_N8N_DATA_DIR="$N8N_DATA_DIR"
  export AI_STUDIO_RENDERS_DIR="$RENDERS_HOST_DIR"
  export AI_STUDIO_TOKEN_DIR="$TOKEN_HOST_DIR"
  export AI_STUDIO_NETWORK="$AI_STUDIO_NETWORK"
  export APP_PORT BIND_ADDR DOMAIN ACME_EMAIL PRODUCTION_MODE
  export POSTGRES_MODE N8N_MODE RENDERER_MODE N8N_PORT CADDY_HTTP_PORT CADDY_HTTPS_PORT
  export IMAGE_TAG
  info "existing installation: profile=$PROFILE data=$DATA_DIR app-port=$APP_PORT postgres=$POSTGRES_MODE n8n=$N8N_MODE renderer=$RENDERER_MODE"
  validate_env_file
  # Detect topology mismatches between .env and .install.env.
  if [[ "$POSTGRES_MODE" == "bundle" ]]; then
    grep -qE '^DATABASE_URL=.*@postgres:5432/' "$ENV_FILE" \
      || die ".install.env says bundled Postgres but .env DATABASE_URL does not point at the bundled postgres service. Refusing to mix configurations."
  else
    grep -qE '^DATABASE_URL=.*@postgres:5432/' "$ENV_FILE" \
      && die ".install.env says external Postgres but .env DATABASE_URL points at the bundled postgres service. Refusing to mix configurations."
  fi
  if [[ "$N8N_MODE" == "bundle" ]]; then
    grep -qx 'N8N_BASE_URL=http://n8n:5678' "$ENV_FILE" \
      || die ".install.env says bundled n8n but .env N8N_BASE_URL is not http://n8n:5678. Refusing to mix configurations."
  else
    grep -qx 'N8N_BASE_URL=http://n8n:5678' "$ENV_FILE" \
      && die ".install.env says external n8n but .env N8N_BASE_URL points at the bundled n8n service. Refusing to mix configurations."
  fi
  if [[ "$RENDERER_MODE" == "demo" ]]; then
    grep -qx 'RENDERER_URL=http://renderer:8080' "$ENV_FILE" \
      || die ".install.env says bundled demo renderer but .env RENDERER_URL is not http://renderer:8080. Refusing to mix configurations."
  else
    grep -qx 'RENDERER_URL=http://renderer:8080' "$ENV_FILE" \
      && die ".install.env says external renderer but .env RENDERER_URL points at the bundled renderer service. Refusing to mix configurations."
  fi
  install -d -m 0755 "$DATA_DIR" "$DATA_DIR/media" "$DATA_DIR/caddy" "$DATA_DIR/caddy/config" "$N8N_DATA_DIR" "$RENDERS_HOST_DIR" "$TOKEN_HOST_DIR"
  ensure_data_dirs
  # Re-run preflight with the existing topology.
  PRODUCTION_MODE="$PRODUCTION_MODE" N8N_MODE="$N8N_MODE" \
    "$SCRIPT_DIR/deploy/scripts/check-requirements.sh" \
    --data-dir "$DATA_DIR" --skip-ports \
    --min-disk-gb "$MIN_DISK_GB" --min-ram-mb "$MIN_RAM_MB" >/dev/null \
    || die "preflight failed for the existing installation; run check-requirements.sh for details."
  # If the stack is already healthy, this is a no-op verification.
  health_args=(--app-url "http://127.0.0.1:${APP_PORT}")
  [[ "$RENDERER_MODE" == "external" ]] && health_args+=(--renderer-url "$RENDERER_URL")
  [[ "$N8N_MODE" == "external" ]] && health_args+=(--n8n-url "$N8N_URL")
  if compose ps --services --filter status=running 2>/dev/null | grep -qx studio-api; then
    if wait_for_services --timeout "$WAIT_TIMEOUT" --app-url "http://127.0.0.1:${APP_PORT}" >/dev/null 2>&1; then
      info "existing installation is already running and healthy; verifying and exiting."
      "$SCRIPT_DIR/deploy/scripts/health-check.sh" "${health_args[@]}" >/dev/null 2>&1 \
        || die "existing stack reported unhealthy on re-run; run ./doctor.sh and ./deploy/scripts/health-check.sh for details."
      print_summary
      exit 0
    fi
    warn "existing stack is not fully healthy; repairing it (start dependencies/app, re-run schema/seed if needed)."
  else
    info "existing installation has no running studio-api; starting/repairing it."
  fi
  ensure_data_dirs
  ensure_token_file
  ensure_images 0
  # Start bundled dependencies, then the app, then verify. Do not seed if users exist.
  compose_profiles=()
  if [[ "$POSTGRES_MODE" == "bundle" ]]; then compose_profiles+=(--profile bundle); fi
  if [[ "$RENDERER_MODE" == "demo" ]]; then compose_profiles+=(--profile demo); fi
  if [[ "$PRODUCTION_MODE" == "1" ]]; then compose_profiles+=(--profile production); fi
  if [[ "$POSTGRES_MODE" == "bundle" ]]; then compose "${compose_profiles[@]}" up --no-build -d postgres; fi
  if [[ "$N8N_MODE" == "bundle" ]]; then compose "${compose_profiles[@]}" up --no-build -d n8n; fi
  if [[ "$RENDERER_MODE" == "demo" ]]; then compose "${compose_profiles[@]}" up --no-build -d renderer; fi
  wait_for_started=()
  [[ "$POSTGRES_MODE" == "bundle" ]] && wait_for_started+=(--service postgres)
  [[ "$N8N_MODE" == "bundle" ]] && wait_for_started+=(--service n8n)
  [[ "$RENDERER_MODE" == "demo" ]] && wait_for_started+=(--service renderer)
  if (( ${#wait_for_started[@]} > 0 )); then
    wait_for_services --timeout "$WAIT_TIMEOUT" "${wait_for_started[@]}" >/dev/null
  fi
  run_schema_and_maybe_seed "$NO_SEED"
  compose "${compose_profiles[@]}" up --no-build -d studio-api
  if [[ "$PRODUCTION_MODE" == "1" ]]; then compose "${compose_profiles[@]}" up --no-build -d caddy; fi
  wait_for_services --timeout "$WAIT_TIMEOUT" --app-url "http://127.0.0.1:${APP_PORT}" >/dev/null
  "$SCRIPT_DIR/deploy/scripts/health-check.sh" "${health_args[@]}" \
    >/dev/null || die "existing installation failed health verification; run ./doctor.sh and inspect logs."
  print_summary
  exit 0
fi

# ---------------------------------------------------------------------------
# Fresh installation: defaults/prompts, preflight, generate, deploy
# ---------------------------------------------------------------------------
if (( INTERACTIVE )); then
  [[ -t 0 ]] || die "--interactive requires a TTY."
  echo "AI Content Studio installation"
  printf 'Profile [quick/production/external] (%s): ' "$PROFILE"; read -r answer; [[ -n "${answer:-}" ]] && PROFILE="$answer"
  printf 'App port (%s): ' "$APP_PORT"; read -r answer; [[ -n "${answer:-}" ]] && APP_PORT="$answer"
  printf 'Bind address (%s): ' "$BIND_ADDR"; read -r answer; [[ -n "${answer:-}" ]] && BIND_ADDR="$answer"
  printf 'Data directory (%s): ' "$DATA_DIR"; read -r answer; [[ -n "${answer:-}" ]] && DATA_DIR="$answer"
  case "$PROFILE" in
    production)
      printf 'Domain (required): '; read -r DOMAIN
      printf 'ACME email (optional): '; read -r ACME_EMAIL
      printf 'Renderer [demo/external] (%s): ' "$RENDERER_MODE"; read -r answer; [[ -n "${answer:-}" ]] && RENDERER_MODE="$answer"
      [[ "$RENDERER_MODE" == "external" ]] && { printf 'Renderer URL: '; read -r RENDERER_URL; }
      ;;
    external)
      POSTGRES_MODE=external; N8N_MODE=external; RENDERER_MODE=external
      printf 'PostgreSQL URL (postgresql+psycopg://...): '; read -r DATABASE_URL
      printf 'n8n base URL: '; read -r N8N_URL
      printf 'Renderer base URL: '; read -r RENDERER_URL
      printf 'Host directory containing n8n database.sqlite (%s): ' "$N8N_DATA_DIR"; read -r answer; [[ -n "${answer:-}" ]] && N8N_DATA_DIR="$answer"
      printf 'Host directory the renderer writes to (%s): ' "$RENDERS_HOST_DIR"; read -r answer; [[ -n "${answer:-}" ]] && RENDERS_HOST_DIR="$answer"
      printf 'Host renderer token file (optional): '; read -r RENDERER_TOKEN_FILE
      ;;
    *)
      POSTGRES_MODE=bundle; N8N_MODE=bundle; RENDERER_MODE=demo
      ;;
  esac
fi

# Re-derive modes for the fresh path (interactive may have changed profile/modes).
if [[ "$PROFILE" == "production" ]]; then
  BIND_ADDR="127.0.0.1"
  PRODUCTION_MODE=1
else
  PRODUCTION_MODE=0
fi
if [[ "$PROFILE" == "external" && -z "$DOMAIN" ]]; then PRODUCTION_MODE=0; fi
if [[ "$POSTGRES_MODE" == "external" && -z "$DATABASE_URL" ]]; then die "external PostgreSQL requires --database-url (or run with --interactive)."; fi
if [[ "$N8N_MODE" == "external" && -z "$N8N_URL" ]]; then die "external n8n requires --n8n-url (or run with --interactive)."; fi
if [[ "$RENDERER_MODE" == "external" && -z "$RENDERER_URL" ]]; then die "external renderer requires --renderer-url (or run with --interactive)."; fi
if [[ "$PROFILE" == "production" && -z "$DOMAIN" ]]; then die "production requires --domain (or run with --interactive)."; fi
if [[ "$RENDERER_MODE" == "external" && -n "$RENDERER_URL" ]]; then RENDERER_URL="${RENDERER_URL%/}"; fi
if [[ "$N8N_MODE" == "external" && -n "$N8N_URL" ]]; then N8N_URL="${N8N_URL%/}"; fi
if [[ "$POSTGRES_MODE" == "external" && -n "$DATABASE_URL" ]]; then DATABASE_URL="$(normalize_postgres_url "$DATABASE_URL")"; fi

if [[ -n "$RENDERER_TOKEN_FILE" && "$RENDERER_MODE" == "external" ]]; then
  [[ -f "$RENDERER_TOKEN_FILE" ]] || die "renderer token file not found: $RENDERER_TOKEN_FILE"
fi

# Create directories before preflight so disk checks use the real data volume.
export AI_STUDIO_DATA_DIR="$DATA_DIR"
export AI_STUDIO_N8N_DATA_DIR="$N8N_DATA_DIR"
export AI_STUDIO_RENDERS_DIR="$RENDERS_HOST_DIR"
export AI_STUDIO_TOKEN_DIR="$TOKEN_HOST_DIR"
export AI_STUDIO_NETWORK="$AI_STUDIO_NETWORK"
export APP_PORT BIND_ADDR DOMAIN ACME_EMAIL PRODUCTION_MODE
export POSTGRES_MODE N8N_MODE RENDERER_MODE N8N_PORT CADDY_HTTP_PORT CADDY_HTTPS_PORT
export IMAGE_TAG
ensure_data_dirs
info "preflight: data=$DATA_DIR app=${BIND_ADDR}:${APP_PORT} postgres=$POSTGRES_MODE n8n=$N8N_MODE renderer=$RENDERER_MODE"
"$SCRIPT_DIR/deploy/scripts/check-requirements.sh" \
  --data-dir "$DATA_DIR" \
  --min-disk-gb "$MIN_DISK_GB" --min-ram-mb "$MIN_RAM_MB" \
  || die "preflight failed; fix the FAIL lines above and rerun. Nothing was deployed."

# Write the secret .env first (including the shared renderer token), then the
# non-secret install topology. A rerun with one file missing is treated as a
# partial install and refuses to guess rather than overwriting secrets.
write_env
write_state
ensure_images 1

info "creating Docker network $AI_STUDIO_NETWORK"
if [[ "$POSTGRES_MODE" == "external" || "$N8N_MODE" == "external" || "$RENDERER_MODE" == "external" ]]; then
  "$SCRIPT_DIR/deploy/scripts/setup-network.sh" --name "$AI_STUDIO_NETWORK" --allow-existing >/dev/null
else
  "$SCRIPT_DIR/deploy/scripts/setup-network.sh" --name "$AI_STUDIO_NETWORK" >/dev/null
fi

info "starting bundled dependencies"
started=()
if [[ "$POSTGRES_MODE" == "bundle" ]]; then compose --profile bundle up --no-build -d postgres; started+=(postgres); fi
if [[ "$N8N_MODE" == "bundle" ]]; then compose --profile bundle up --no-build -d n8n; started+=(n8n); fi
if [[ "$RENDERER_MODE" == "demo" ]]; then compose --profile demo up --no-build -d renderer; started+=(renderer); fi
if (( ${#started[@]} > 0 )); then
  wait_args=()
  for svc in "${started[@]}"; do wait_args+=(--service "$svc"); done
  wait_for_services --timeout "$WAIT_TIMEOUT" "${wait_args[@]}" >/dev/null
fi

info "applying schema and checking for existing users"
run_schema_and_maybe_seed

info "starting the web app"
if [[ "$PRODUCTION_MODE" == "1" ]]; then info "starting Caddy for $DOMAIN"; fi
compose up --no-build -d studio-api
if [[ "$PRODUCTION_MODE" == "1" ]]; then compose --profile production up --no-build -d caddy; fi
wait_for_services --timeout "$WAIT_TIMEOUT" --app-url "http://127.0.0.1:${APP_PORT}" >/dev/null
health_args=(--app-url "http://127.0.0.1:${APP_PORT}")
[[ "$RENDERER_MODE" == "external" ]] && health_args+=(--renderer-url "$RENDERER_URL")
[[ "$N8N_MODE" == "external" ]] && health_args+=(--n8n-url "$N8N_URL")
"$SCRIPT_DIR/deploy/scripts/health-check.sh" "${health_args[@]}" || die "health checks failed; run ./doctor.sh and inspect logs."

print_summary
exit 0