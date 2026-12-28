#!/usr/bin/env bash
# uninstall.sh - remove containers/network. Data and configuration are preserved
# by default; --purge-data deletes data only after an explicit confirmation and a backup.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"

PURGE=0
ASSUME_YES=0
NO_BACKUP=0
while [[ $# -gt 0 ]]; do
  case "$1" in
    --purge-data) PURGE=1; shift ;;
    --yes) ASSUME_YES=1; shift ;;
    --no-backup) NO_BACKUP=1; shift ;;
    -h|--help) sed -n '2,8p' "$0"; exit 0 ;;
    *) die "unknown option: $1 (try --help)" ;;
  esac
done

load_install_env

if (( PURGE )); then
  if (( ! ASSUME_YES )); then
    if [[ -t 0 ]]; then
      printf 'This will DELETE the installation data directory (%s), the PostgreSQL volume and generated config.\n' "$AI_STUDIO_DATA_DIR"
      read -r -p 'Type PURGE to continue: ' reply
      [[ "$reply" == "PURGE" ]] || die "aborted; nothing was deleted."
    else
      die "--purge-data requires --yes (or an interactive 'PURGE' confirmation)."
    fi
  fi
  if (( ! NO_BACKUP )); then
    backup_dir="$APP_DIR/backups/pre-purge-$(date -u +%Y%m%dT%H%M%SZ)"
    info "creating a safety backup before purge at $backup_dir"
    "$SCRIPT_DIR/backup.sh" --output "$backup_dir" --quiet || die "safety backup failed; aborting before purge."
  else
    warn "--no-backup: no safety backup will be created"
  fi
fi

info "stopping stack"
lc_stop_stack

profiles=()
[[ "${POSTGRES_MODE:-bundle}" == "bundle" || "${N8N_MODE:-bundle}" == "bundle" ]] && profiles+=(--profile bundle)
[[ "${RENDERER_MODE:-demo}" == "demo" ]] && profiles+=(--profile demo)
[[ "${PRODUCTION_MODE:-0}" == "1" ]] && profiles+=(--profile production)
compose "${profiles[@]}" down --remove-orphans || warn "compose down reported a non-zero status (continuing)"

if docker network inspect "$AI_STUDIO_NETWORK" >/dev/null 2>&1; then
  containers="$(docker network inspect -f '{{len .Containers}}' "$AI_STUDIO_NETWORK" 2>/dev/null || echo 0)"
  if [[ "$containers" == "0" ]]; then
    docker network rm "$AI_STUDIO_NETWORK" >/dev/null 2>&1 || warn "could not remove network $AI_STUDIO_NETWORK (in use?)"
  else
    warn "network $AI_STUDIO_NETWORK still has containers; left in place"
  fi
fi

if (( PURGE )); then
  printf 'Purging data directory %s and PostgreSQL volumes...\n' "$AI_STUDIO_DATA_DIR"
  rm -rf "$AI_STUDIO_DATA_DIR"
  while IFS= read -r vol; do
    [[ -n "$vol" ]] && docker volume rm -f "$vol" >/dev/null 2>&1 || true
  done < <(docker volume ls --format '{{.Name}}' --filter "label=com.docker.compose.project=${COMPOSE_PROJECT_NAME}" 2>/dev/null || true)
  rm -f "$ENV_FILE" "$INSTALL_ENV"
  printf 'Data/config purged. Safety backup: %s\n' "${backup_dir:-none (--no-backup)}"
else
  printf '\nAI Content Studio uninstalled (containers/network removed).\n'
  printf 'Preserved (never deleted by default):\n'
  printf '  data directory:  %s\n' "$AI_STUDIO_DATA_DIR"
  printf '  .env:            %s (mode 600)\n' "$ENV_FILE"
  printf '  install state:   %s\n' "$INSTALL_ENV"
  printf '  postgres volume: %s_postgres-data (if present)\n' "$COMPOSE_PROJECT_NAME"
  printf 'Docker images were not removed.\n'
  printf 'Start again with: ./start.sh\n'
fi