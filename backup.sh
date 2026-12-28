#!/usr/bin/env bash
# backup.sh - database + n8n + media/renders + config backup. Safe to run while
# the stack is up; the Postgres dump and SQLite backup are consistent snapshots.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"

OUTPUT=""
QUIET=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --output) OUTPUT="${2:?--output requires a value}"; shift 2 ;;
    --quiet) QUIET=1; shift ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
done

load_install_env
OUTPUT="${OUTPUT:-$AI_STUDIO_DATA_DIR/backups/$(date -u +%Y%m%dT%H%M%SZ)}"
if [[ -e "$OUTPUT" && -n "$(ls -A "$OUTPUT" 2>/dev/null || true)" ]]; then
  die "backup output already exists and is not empty: $OUTPUT (choose another --output)"
fi
TMP="${OUTPUT}.tmp.$$"
cleanup() { [[ -d "$TMP" ]] && rm -rf "$TMP"; }
trap cleanup EXIT
mkdir -p "$TMP/config"
chmod 700 "$TMP"
log() { (( QUIET )) || printf 'INFO  %s\n' "$*"; }

log "creating backup in $OUTPUT"
# Postgres dump (custom format).
if [[ "${POSTGRES_MODE:-bundle}" == "bundle" ]]; then
  log "dumping PostgreSQL n8n_content"
  compose exec -T postgres pg_dump -U studio -d n8n_content -Fc > "$TMP/n8n_content.dump"
else
  pg_url="$(printf '%s' "$DATABASE_URL" | sed -E 's#^postgresql\+psycopg://#postgresql://#')"
  log "dumping external PostgreSQL"
  docker run --rm --network "$AI_STUDIO_NETWORK" -e PGURL="$pg_url" postgres:16-alpine \
    pg_dump "$PGURL" -Fc > "$TMP/n8n_content.dump"
fi
if [[ ! -s "$TMP/n8n_content.dump" ]]; then
  die "PostgreSQL dump is empty; refusing to create a backup"
fi
if ! docker run --rm -i postgres:16-alpine pg_restore -l < "$TMP/n8n_content.dump" >/dev/null 2>&1; then
  die "PostgreSQL dump failed validation (pg_restore -l)"
fi
log "PostgreSQL dump validated"

# n8n data directory (includes its SQLite database and any queues/files).
n8n_dir="${AI_STUDIO_N8N_DATA_DIR:-$AI_STUDIO_DATA_DIR/n8n}"
if [[ -d "$n8n_dir" ]]; then
  log "archiving n8n data ($n8n_dir)"
  tar -C "$n8n_dir" -czf "$TMP/n8n-data.tar.gz" .
  if [[ -f "$n8n_dir/database.sqlite" ]]; then
    log "creating consistent n8n SQLite snapshot"
    docker run --rm \
      -v "$n8n_dir:/data:ro" -v "$TMP:/backup" \
      "ai-studio-studio-api:${IMAGE_TAG:-latest}" \
      python -c 'import os, sqlite3; os.makedirs("/backup/n8n", exist_ok=True); s=sqlite3.connect("/data/database.sqlite"); d=sqlite3.connect("/backup/n8n/database.sqlite"); s.backup(d); d.close(); s.close()'
  fi
else
  warn "n8n data directory $n8n_dir not found; n8n data is not included"
fi

# App media, renderer outputs, Caddy config.
media_dir="$AI_STUDIO_DATA_DIR/media"
renders_dir="${AI_STUDIO_RENDERS_DIR:-$AI_STUDIO_DATA_DIR/renders}"
caddy_dir="$AI_STUDIO_DATA_DIR/caddy"
[[ -d "$media_dir" ]] || die "media directory $media_dir is missing"
tar -C "$media_dir" -czf "$TMP/media.tar.gz" .
[[ -d "$renders_dir" ]] && tar -C "$renders_dir" -czf "$TMP/renders.tar.gz" . || warn "renders directory missing"
[[ -d "$caddy_dir" ]] && tar -C "$caddy_dir" -czf "$TMP/caddy-config.tar.gz" . || true

# Configuration/secrets (backup is 0700; restore with --restore-config only when intended).
cp "$ENV_FILE" "$TMP/config/.env"
cp "$INSTALL_ENV" "$TMP/config/.install.env"
token_dir="${AI_STUDIO_TOKEN_DIR:-$AI_STUDIO_DATA_DIR/renderer}"
[[ -f "$token_dir/token" ]] && cp "$token_dir/token" "$TMP/config/renderer.token" || true
[[ -f "$AI_STUDIO_DATA_DIR/secrets.env" ]] && cp "$AI_STUDIO_DATA_DIR/secrets.env" "$TMP/config/secrets.env" || true

# Manifest + checksums.
{
  printf 'ai-studio backup\n'
  printf 'created_utc=%s\n' "$(date -u +%Y-%m-%dT%H:%M:%SZ)"
  printf 'profile=%s\n' "${PROFILE:-unknown}"
  printf 'data_dir=%s\n' "$AI_STUDIO_DATA_DIR"
  printf 'app_port=%s\n' "${APP_PORT:-8080}"
  printf 'network=%s\n' "$AI_STUDIO_NETWORK"
  printf 'image_tag=%s\n' "${IMAGE_TAG:-latest}"
  printf 'postgres_mode=%s\nn8n_mode=%s\nrenderer_mode=%s\n' \
    "${POSTGRES_MODE:-bundle}" "${N8N_MODE:-bundle}" "${RENDERER_MODE:-demo}"
  printf 'files:\n'
  (cd "$TMP" && find . -type f -printf '%p %s\n' | sort)
  printf 'sha256:\n'
  (cd "$TMP" && find . -type f ! -name manifest.txt -print0 | sort -z | xargs -0 sha256sum)
} > "$TMP/manifest.txt"

for f in n8n-data.tar.gz media.tar.gz renders.tar.gz caddy-config.tar.gz; do
  [[ -f "$TMP/$f" ]] && tar -tzf "$TMP/$f" >/dev/null || die "backup archive $f is missing or invalid"
done

rm -rf "$OUTPUT"
mv "$TMP" "$OUTPUT"
trap - EXIT
chmod 700 "$OUTPUT"
size="$(du -sh "$OUTPUT" | cut -f1)"
printf 'Backup written: %s (%s)\n' "$OUTPUT" "$size"
printf 'Contains: PostgreSQL dump, n8n data/SQLite, media, renders, Caddy config, .env/.install.env/token.\n'