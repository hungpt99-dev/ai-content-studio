#!/usr/bin/env bash
# start.sh - start the installed stack without touching data or configuration.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"

load_install_env
require_data
lc_ensure_images 0
lc_start_dependencies
lc_start_app
if ! lc_wait_ready; then
  die "Stack did not become healthy after start.
Recovery: run ./doctor.sh for details, inspect:
  docker compose -f deploy/compose.yml logs --tail=200
and, if the data or configuration is damaged, restore from a backup:
  ./backup.sh --output /tmp/pre-restore && ./restore.sh /tmp/pre-restore"
fi
printf '\nAI Content Studio started\n'
printf '  App URL:        http://127.0.0.1:%s\n' "${APP_PORT:-8080}"
printf '  n8n:            %s\n' "$(lc_env_value N8N_BASE_URL)"
printf '  Renderer:       %s\n' "$(lc_env_value RENDERER_URL)"
printf '  Data:           %s\n' "${AI_STUDIO_DATA_DIR}"
printf '  Logs:           docker compose -f deploy/compose.yml logs --tail=200\n'