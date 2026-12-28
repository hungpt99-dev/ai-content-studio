#!/usr/bin/env bash
# Create or reuse the AI Content Studio Docker network.
#
# The installer creates a project-labelled bridge network. If the network
# already exists and is idle/user-defined, it is reused; an in-use network
# without AI Studio labels is refused so this installer cannot silently attach
# to someone else's network.
#
# Usage: setup-network.sh [--name NAME] [--quiet]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

NETWORK_NAME="$AI_STUDIO_NETWORK"
QUIET=0
ALLOW_EXISTING=0

usage() {
  cat <<'EOF'
Usage: setup-network.sh [--name NAME] [--quiet]

Creates (or reuses) the Docker bridge network used by the compose stack.
With --quiet, prints only the network name on stdout.
EOF
}

while (( $# > 0 )); do
  case "$1" in
    --name) NETWORK_NAME="${2:?--name requires a value}"; shift 2 ;;
    --quiet) QUIET=1; shift ;;
    --allow-existing) ALLOW_EXISTING=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

need_docker
[[ "$NETWORK_NAME" =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || die "invalid network name: $NETWORK_NAME"

if docker network inspect "$NETWORK_NAME" >/dev/null 2>&1; then
  driver="$(docker network inspect -f '{{.Driver}}' "$NETWORK_NAME")"
  case "$driver" in
    bridge) ;;
    *) die "network '$NETWORK_NAME' exists but uses driver '$driver'; expected bridge. Choose another --name." ;;
  esac
  managed="$(docker network inspect -f '{{index .Labels "com.ai-studio.managed"}}' "$NETWORK_NAME" 2>/dev/null || true)"
  containers="$(docker network inspect -f '{{len .Containers}}' "$NETWORK_NAME" 2>/dev/null || echo 0)"
  if [[ "$managed" == "true" ]]; then
    (( QUIET )) || ok "reusing managed network $NETWORK_NAME"
  elif (( containers == 0 )); then
    (( QUIET )) || warn "reusing idle network $NETWORK_NAME (not labelled AI Studio); it will be used as-is."
  elif (( ALLOW_EXISTING )); then
    (( QUIET )) || warn "reusing in-use network $NETWORK_NAME because --allow-existing was given; verify it contains only the external services this installation should share."
  else
    die "network '$NETWORK_NAME' is in use by other containers and is not labelled AI Studio. Use a different --name (for example ai-studio-net-2) or remove the old stack."
  fi
  (( QUIET )) && printf '%s\n' "$NETWORK_NAME"
  exit 0
fi

(( QUIET )) || info "creating Docker network $NETWORK_NAME"
docker network create \
  --driver bridge \
  --label com.ai-studio.managed=true \
  --label com.ai-studio.project="${COMPOSE_PROJECT_NAME:-ai-studio}" \
  "$NETWORK_NAME" >/dev/null
(( QUIET )) && printf '%s\n' "$NETWORK_NAME"
(( QUIET )) || ok "created Docker network $NETWORK_NAME"