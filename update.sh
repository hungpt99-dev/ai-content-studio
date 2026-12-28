#!/usr/bin/env bash
# update.sh - rebuild/refresh the application, keep data/config, verify health, roll back on failure.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"

NO_BACKUP=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --no-backup) NO_BACKUP=1; shift ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
done

load_install_env
require_data
lc_health_args

APP_TAG="ai-studio-studio-api:${IMAGE_TAG:-latest}"
RENDERER_TAG="ai-studio-renderer:${IMAGE_TAG:-latest}"
PRE_APP_TAG="${APP_TAG}-pre-update"
PRE_RENDERER_TAG="${RENDERER_TAG}-pre-update"

BACKUP_DIR=""
if (( ! NO_BACKUP )); then
  BACKUP_DIR="$AI_STUDIO_DATA_DIR/backups/pre-update-$(date -u +%Y%m%dT%H%M%SZ)"
  info "creating pre-update backup at $BACKUP_DIR"
  if ! "$SCRIPT_DIR/backup.sh" --output "$BACKUP_DIR" --quiet; then
    die "pre-update backup failed; aborting before changing anything. Recovery: keep the current stack and inspect logs."
  fi
else
  warn "no pre-update backup (--no-backup)"
fi

# Keep the previous image for rollback.
if docker image inspect "$APP_TAG" >/dev/null 2>&1; then
  docker tag "$APP_TAG" "$PRE_APP_TAG"
fi
if [[ "${RENDERER_MODE:-demo}" == "demo" ]] && docker image inspect "$RENDERER_TAG" >/dev/null 2>&1; then
  docker tag "$RENDERER_TAG" "$PRE_RENDERER_TAG"
fi

info "building studio-api image $APP_TAG from the current checkout"
lc_ensure_images 1

info "applying schema (create_all is idempotent; existing data is not dropped)"
compose run --rm --no-deps -T studio-api python - <<'PY'
from app.db import engine
from app.models import Base
Base.metadata.create_all(bind=engine)
print("schema ok")
PY

info "restarting bundled dependencies, app and reverse proxy"
lc_start_dependencies
lc_start_app

if ! lc_wait_ready; then
  warn "update health check failed; rolling back the application/renderer images"
  if docker image inspect "$PRE_APP_TAG" >/dev/null 2>&1; then
    docker tag "$PRE_APP_TAG" "$APP_TAG"
  fi
  if [[ "${RENDERER_MODE:-demo}" == "demo" ]] && docker image inspect "$PRE_RENDERER_TAG" >/dev/null 2>&1; then
    docker tag "$PRE_RENDERER_TAG" "$RENDERER_TAG"
  fi
  "$ROOT/deploy/scripts/migrate-render-queue.sh" || true
compose up --no-build -d studio-api
  if [[ "${PRODUCTION_MODE:-0}" == "1" ]]; then
    compose --profile production up --no-build -d caddy
  fi
  if lc_wait_ready 120; then
    die "update rolled back to the previous image because the new build failed health checks.
The previous image is running. Data was not deleted. Backup: ${BACKUP_DIR:-none (--no-backup)}
If the rollback is also unhealthy, inspect logs and restore from the backup:
  ./restore.sh ${BACKUP_DIR:-<backup-dir>}"
  else
    die "update failed and rollback is also unhealthy. Keep the stack stopped or inspect logs:
  docker compose -f deploy/compose.yml logs --tail=200
Backup for recovery: ${BACKUP_DIR:-none (--no-backup)}
Restore: ./restore.sh ${BACKUP_DIR:-<backup-dir>}"
  fi
fi

printf '\nAI Content Studio updated successfully\n'
printf '  App URL:        http://127.0.0.1:%s\n' "${APP_PORT:-8080}"
printf '  Data preserved: %s\n' "$AI_STUDIO_DATA_DIR"
printf '  Backup:         %s\n' "${BACKUP_DIR:-none (--no-backup)}"
printf '  Pre-update tag: %s\n' "$PRE_APP_TAG"
printf '  To roll back manually: docker tag %s %s && ./start.sh\n' "$PRE_APP_TAG" "$APP_TAG"