#!/usr/bin/env bash
# stop.sh - stop the stack and keep every container, volume and data directory.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=deploy/lib/common.sh
source "$SCRIPT_DIR/deploy/lib/common.sh"
# shellcheck source=deploy/lib/lifecycle.sh
source "$SCRIPT_DIR/deploy/lib/lifecycle.sh"

load_install_env
require_data
lc_stop_stack
printf '\nAI Content Studio stopped.\n'
printf 'Data preserved: %s\n' "${AI_STUDIO_DATA_DIR}"
printf 'Start again with: ./start.sh\n'