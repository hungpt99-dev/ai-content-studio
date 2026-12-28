#!/usr/bin/env bash
# restore.sh BACKUP_DIR -- restore data into the current installation.
# A safety backup is taken by default; the old data is kept in .pre-restore-* dirs.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"

BACKUP_DIR=""
ASSUME_YES=0
RESTORE_CONFIG=0
NO_SAFETY=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --yes) ASSUME_YES=1; shift ;;
    --restore-config) RESTORE_CONFIG=1; shift ;;
    --no-safety-backup) NO_SAFETY=1; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    -*) die "unknown option: $1 (try --help)" ;;
    *) [[ -z "$BACKUP_DIR" ]] && BACKUP_DIR="$1" || die "too many arguments"; shift ;;
  esac
done

[[ -n "$BACKUP_DIR" ]] || die "usage: ./restore.sh BACKUP_DIR [--yes] [--restore-config] [--no-safety-backup]"
[[ -d "$BACKUP_DIR" ]] || die "backup directory not found: $BACKUP_DIR"
[[ -f "$BACKUP_DIR/manifest.txt" ]] || die "not a valid backup (no manifest.txt): $BACKUP_DIR"
[[ -f "$BACKUP_DIR/n8n_content.dump" ]] || die "backup has no PostgreSQL dump: $BACKUP_DIR"

load_install_env

if (( ! ASSUME_YES )); then
  if [[ -t 0 ]]; then
    printf 'This will REPLACE the current installation data in %s with the backup.\n' "$AI_STUDIO_DATA_DIR"
    printf 'A safety backup is created first. Type RESTORE to continue: '
    read -r reply
    [[ "$reply" == "RESTORE" ]] || die "aborted; nothing was restored."
  else
    die "refusing to restore without --yes in a non-interactive shell."
  fi
fi

if (( NO_SAFETY )); then
  warn "--no-safety-backup: no safety copy of the current data will be made"
else
  safety="$AI_STUDIO_DATA_DIR/backups/pre-restore-$(date -u +%Y%m%dT%H%M%SZ)"
  info "creating safety backup at $safety"
  "$SCRIPT_DIR/backup.sh" --output "$safety" --quiet || die "safety backup failed; aborting restore."
fi

# Keep the database up for the restore; stop writers.
compose stop studio-api >/dev/null 2>&1 || true
if [[ "${RENDERER_MODE:-demo}" == "demo" ]]; then
  compose --profile demo stop renderer >/dev/null 2>&1 || true
fi
if [[ "${N8N_MODE:-bundle}" == "bundle" ]]; then
  compose --profile bundle stop n8n >/dev/null 2>&1 || true
fi

restore_tar() {
  local archive="$1" dest="$2" tmp stale
  [[ -f "$archive" ]] || { warn "archive missing, skipped: $archive"; return 0; }
  tmp="$(mktemp -d)"
  tar -xzf "$archive" -C "$tmp" || { rm -rf "$tmp"; die "failed to extract $archive"; }
  if [[ -d "$dest" ]]; then
    stale="${dest}.pre-restore-$(date -u +%Y%m%dT%H%M%SZ)"
    mv "$dest" "$stale"
  fi
  mkdir -p "$dest"
  cp -a "$tmp/." "$dest/"
  rm -rf "$tmp"
  printf 'RESTORED %s (previous data preserved at %s)\n' "$dest" "${stale:-none}"
}

log "restoring PostgreSQL dump"
if [[ "${POSTGRES_MODE:-bundle}" == "bundle" ]]; then
  compose --profile bundle up --no-build -d postgres >/dev/null
  compose exec -T postgres pg_restore -U studio -d n8n_content --clean --if-exists < "$BACKUP_DIR/n8n_content.dump"
else
  pg_url="$(printf '%s' "$DATABASE_URL" | sed -E 's#^postgresql\+psycopg://#postgresql://#')"
  docker run --rm -i --network "$AI_STUDIO_NETWORK" -e PGURL="$pg_url" \
    -v "$BACKUP_DIR:/backup:ro" postgres:16-alpine \
    pg_restore -d "$PGURL" --clean --if-exists /backup/n8n_content.dump
fi

if [[ -f "$BACKUP_DIR/n8n-data.tar.gz" ]]; then
  restore_tar "$BACKUP_DIR/n8n-data.tar.gz" "${AI_STUDIO_N8N_DATA_DIR:-$AI_STUDIO_DATA_DIR/n8n}"
elif [[ -f "$BACKUP_DIR/n8n/database.sqlite" && -d "${AI_STUDIO_N8N_DATA_DIR:-$AI_STUDIO_DATA_DIR/n8n}" ]]; then
  n8n_dest="${AI_STUDIO_N8N_DATA_DIR:-$AI_STUDIO_DATA_DIR/n8n}"
  stale="${n8n_dest}/database.sqlite.pre-restore-$(date -u +%Y%m%dT%H%M%SZ)"
  mv "$n8n_dest/database.sqlite" "$stale"
  cp "$BACKUP_DIR/n8n/database.sqlite" "$n8n_dest/database.sqlite"
  rm -f "$n8n_dest/database.sqlite-wal" "$n8n_dest/database.sqlite-shm"
  printf 'RESTORED %s/database.sqlite (old file at %s)\n' "$n8n_dest" "$stale"
fi
if [[ "${N8N_MODE:-bundle}" == "bundle" ]]; then
  n8n_restored="${AI_STUDIO_N8N_DATA_DIR:-$AI_STUDIO_DATA_DIR/n8n}"
  chown -R 1000:1000 "$n8n_restored" 2>/dev/null || warn "could not chown $n8n_restored to UID 1000 for the bundled n8n"
fi

restore_tar "$BACKUP_DIR/media.tar.gz" "$AI_STUDIO_DATA_DIR/media"
restore_tar "$BACKUP_DIR/renders.tar.gz" "${AI_STUDIO_RENDERS_DIR:-$AI_STUDIO_DATA_DIR/renders}"
restore_tar "$BACKUP_DIR/caddy-config.tar.gz" "$AI_STUDIO_DATA_DIR/caddy"

if (( RESTORE_CONFIG )); then
  info "restoring configuration/secrets from the backup"
  cp "$BACKUP_DIR/config/.env" "$ENV_FILE"
  cp "$BACKUP_DIR/config/.install.env" "$INSTALL_ENV"
  [[ -f "$BACKUP_DIR/config/renderer.token" ]] && cp "$BACKUP_DIR/config/renderer.token" "${AI_STUDIO_TOKEN_DIR:-$AI_STUDIO_DATA_DIR/renderer}/token"
  chmod 600 "$ENV_FILE" "$INSTALL_ENV"
  warn "configuration restored; re-run ./doctor.sh and verify the profile/paths (the backup may use a different topology)."
fi

info "starting the stack"
lc_start_dependencies
lc_start_app
if ! lc_wait_ready; then
  die "restore completed but the stack is not healthy.
Safety backup: ${safety:-none (--no-safety-backup)}
Inspect: docker compose -f deploy/compose.yml logs --tail=200
If the backup itself is bad, the safety backup is intact."
fi

printf '\nRestore complete from %s\n' "$BACKUP_DIR"
printf '  App URL:        http://127.0.0.1:%s\n' "${APP_PORT:-8080}"
printf '  Data:           %s\n' "$AI_STUDIO_DATA_DIR"
printf '  Safety backup:  %s\n' "${safety:-none (--no-safety-backup)}"