#!/usr/bin/env bash
# Preflight checks: OS/arch, Docker Engine/Compose v2, RAM/disk, ports, tools.
# Usage: check-requirements.sh [--data-dir DIR] [--min-ram-mb N] [--min-disk-gb N]
#                              [--port PORT]... [--help]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

DATA_DIR="${AI_STUDIO_DATA_DIR:-$DEFAULT_DATA_DIR}"
MIN_RAM_MB=2048
MIN_DISK_GB=10
PORTS=()
SKIP_PORTS=0

usage() {
  cat <<'EOF'
Usage: check-requirements.sh [options]

Checks the host before installation. Exits nonzero on a blocking problem.

Options:
  --data-dir DIR         Path whose free disk space is checked (default: ./.data)
  --min-ram-mb N         Minimum RAM in MiB (default: 2048)
  --min-disk-gb N        Minimum free disk in GiB (default: 10)
  --port PORT            Also check that this TCP port is free (repeatable)
  -h, --help             Show this help

The installer also checks APP_PORT, N8N_PORT and Production proxy ports.
EOF
}

while (( $# > 0 )); do
  case "$1" in
    --data-dir) DATA_DIR="${2:?--data-dir requires a value}"; shift 2 ;;
    --min-ram-mb) MIN_RAM_MB="${2:?--min-ram-mb requires a value}"; shift 2 ;;
    --min-disk-gb) MIN_DISK_GB="${2:?--min-disk-gb requires a value}"; shift 2 ;;
    --port) PORTS+=("${2:?--port requires a value}"); shift 2 ;;
    --skip-ports) SKIP_PORTS=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

errors=0
warnings=0
pass() { printf 'PASS  %s\n' "$*"; }
fail() { printf 'FAIL  %s\n' "$*"; errors=$((errors + 1)); }
warnline() { printf 'WARN  %s\n' "$*"; warnings=$((warnings + 1)); }

printf 'AI Content Studio preflight\n'
printf '==========================\n'

# OS and architecture.
if [[ "$(uname -s)" != "Linux" ]]; then
  fail "this installer supports Linux only (detected $(uname -s))."
else
  pass "kernel $(uname -r) on $(uname -s)"
fi

if [[ -r /etc/os-release ]]; then
  # shellcheck disable=SC1091
  . /etc/os-release
  printf 'INFO  distro: %s (%s %s)\n' "${PRETTY_NAME:-unknown}" "${ID:-unknown}" "${VERSION_ID:-unknown}"
  case "${ID:-}" in
    ubuntu|debian)
      pass "distribution is supported by the documented Ubuntu/Debian path"
      ;;
    *)
      warnline "distribution '$ID' is outside the documented Ubuntu/Debian path; Docker is still required."
      ;;
  esac
else
  warnline "/etc/os-release not found; distribution could not be detected."
fi

case "$(uname -m)" in
  x86_64|amd64) pass "architecture x86_64/amd64" ;;
  aarch64|arm64) pass "architecture aarch64/arm64" ;;
  *) fail "unsupported architecture $(uname -m) (expected x86_64/amd64 or aarch64/arm64)" ;;
esac

# Required host tools.
for tool in curl openssl tar ss df free awk sed grep install; do
  if command -v "$tool" >/dev/null 2>&1; then
    pass "tool: $tool"
  else
    fail "required tool not found: $tool"
  fi
done

# Docker Engine.
if command -v docker >/dev/null 2>&1; then
  if docker info >/dev/null 2>&1; then
    pass "Docker Engine $(docker version --format '{{.Server.Version}}' 2>/dev/null || echo unknown) is running"
  else
    fail "Docker CLI found but the daemon is not running/accessible. Start Docker or run with sudo/add your user to the docker group."
  fi
else
  fail "Docker CLI not found. Install Docker Engine and Docker Compose v2 from the official Docker repository."
fi

# Docker Compose v2.
if docker compose version >/dev/null 2>&1; then
  compose_version="$(docker compose version --short 2>/dev/null || docker compose version | awk 'NR==1{print $2}')"
  compose_major="${compose_version%%.*}"
  if [[ "$compose_major" =~ ^[2-9][0-9]*$ ]]; then
    pass "Docker Compose v2 ($compose_version)"
  else
    fail "Docker Compose v2 is required (found $compose_version). Install the compose v2 plugin."
  fi
else
  fail "Docker Compose v2 plugin not found. Install the compose v2 plugin (docker-compose-v2 / docker compose)."
fi

# RAM.
mem_total_mb="$(free -m | awk '/^Mem:/ {print $2; exit}')"
if [[ "${mem_total_mb:-0}" =~ ^[0-9]+$ ]] && (( mem_total_mb >= MIN_RAM_MB )); then
  pass "RAM ${mem_total_mb} MiB (minimum ${MIN_RAM_MB} MiB)"
  if (( mem_total_mb < 4096 )); then
    warnline "RAM is below the 4096 MiB recommendation for rendering/build workloads."
  fi
else
  fail "RAM ${mem_total_mb:-0} MiB is below the ${MIN_RAM_MB} MiB minimum."
fi

# Disk space on the data directory (or its parent).
check_dir="$(dirname "$DATA_DIR")"
[[ -d "$DATA_DIR" ]] || install -d -m 0755 "$DATA_DIR" 2>/dev/null || true
disk_avail_kb="$(df -Pk "$check_dir" | awk 'NR==2 {print $4}')"
if [[ "${disk_avail_kb:-0}" =~ ^[0-9]+$ ]]; then
  disk_avail_gb=$(( disk_avail_kb / 1024 / 1024 ))
  if (( disk_avail_gb >= MIN_DISK_GB )); then
    pass "disk: ${disk_avail_gb} GiB free on $(df -P "$check_dir" | awk 'NR==2 {print $6}') (minimum ${MIN_DISK_GB} GiB)"
  else
    fail "disk: ${disk_avail_gb} GiB free on $(df -P "$check_dir" | awk 'NR==2 {print $6}') is below the ${MIN_DISK_GB} GiB minimum."
  fi
else
  fail "could not determine free disk space for $check_dir"
fi

# Ports.
if (( SKIP_PORTS )); then
  printf 'SKIP  port checks (--skip-ports; existing stack already owns its published ports)\n'
else
check_port() {
  local port="$1" label="${2:-port}"
  if ! [[ "$port" =~ ^[0-9]+$ ]] || (( port < 1 || port > 65535 )); then
    fail "$label: invalid port '$port'"
    return
  fi
  if ss -ltnH "sport = :$port" 2>/dev/null | grep -q .; then
    local detail
    detail="$(ss -ltnp "sport = :$port" 2>/dev/null | head -n2 | tr '\n' ' ' || true)"
    fail "$label: TCP port $port is already in use ($detail)"
  else
    pass "$label: TCP port $port is free"
  fi
}

check_port "${APP_PORT:-8080}" "APP_PORT"
if [[ "${N8N_MODE:-bundle}" == "bundle" ]]; then
  check_port "${N8N_PORT:-5678}" "N8N_PORT"
fi
if [[ "${PRODUCTION_MODE:-0}" == "1" ]]; then
  check_port "${CADDY_HTTP_PORT:-80}" "Caddy HTTP"
  check_port "${CADDY_HTTPS_PORT:-443}" "Caddy HTTPS"
fi
for port in "${PORTS[@]}"; do
  check_port "$port" "user port"
done
fi

printf '==========================\n'
if (( errors > 0 )); then
  printf 'RESULT: %d blocking error(s), %d warning(s).\n' "$errors" "$warnings"
  printf 'Resolve the FAIL lines above before running install.sh.\n'
  exit 1
fi
printf 'RESULT: OK (%d warning(s)).\n' "$warnings"
exit 0