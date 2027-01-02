#!/usr/bin/env bash
# Generate high-entropy secrets for AI Content Studio.
#
# This script never prints secrets by default and never overwrites an existing
# secret file unless --reuse is passed (reuse is for resuming an interrupted
# install; it does not rotate secrets).
#
# Usage:
#   generate-secrets.sh --output FILE [--reuse] [--stdout]
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# shellcheck source=../lib/common.sh
source "$SCRIPT_DIR/../lib/common.sh"

OUTPUT=""
REUSE=0
STDOUT=0

usage() {
  cat <<'EOF'
Usage: generate-secrets.sh --output FILE [--reuse] [--stdout]

Generates:
  STUDIO_SECRET_KEY, STUDIO_ENCRYPTION_KEY, STUDIO_ADMIN_PASSWORD,
  STUDIO_MANAGER_PASSWORD, POSTGRES_PASSWORD, N8N_ENCRYPTION_KEY,
  RENDERER_TOKEN, N8N_WEBHOOK_SECRET, N8N_CALLBACK_SECRET

STUDIO_ENCRYPTION_KEY is base64-encoded 32 random bytes
(openssl rand -base64 32); all other values are hex-encoded. The output
file is created with mode 0600. Existing files are never overwritten unless
--reuse is given (reuse keeps the existing values intact).
EOF
}

while (( $# > 0 )); do
  case "$1" in
    --output) OUTPUT="${2:?--output requires a path}"; shift 2 ;;
    --reuse) REUSE=1; shift ;;
    --stdout) STDOUT=1; shift ;;
    -h|--help) usage; exit 0 ;;
    *) die "unknown argument: $1 (try --help)" ;;
  esac
done

hex() {
  local bytes="${1:-32}"
  command -v openssl >/dev/null 2>&1 || die "openssl is required to generate secrets securely"
  openssl rand -hex "$bytes"
}

secret() {
  # 256 bits for keys/tokens, 192 bits for passwords.
  if [[ "$1" == "password" ]]; then hex 24; else hex 32; fi
}

b64key() {
  command -v openssl >/dev/null 2>&1 || die "openssl is required to generate secrets securely"
  openssl rand -base64 32 | tr -d '\n'
}

[[ -n "$OUTPUT" || $STDOUT -eq 1 ]] || { usage >&2; exit 2; }
if (( $STDOUT == 0 )); then
  [[ -n "$OUTPUT" ]] || { echo "ERROR: --output is required unless --stdout is used" >&2; exit 2; }
  [[ "$OUTPUT" != -* ]] || die "refusing to write to an option-looking path: $OUTPUT"
  if [[ -e "$OUTPUT" && $REUSE -eq 0 ]]; then
    die "refusing to overwrite existing secrets file: $OUTPUT (use --reuse only when resuming an interrupted install)"
  fi
  if [[ -e "$OUTPUT" && $REUSE -eq 1 ]]; then
    mkdir -p "$(dirname "$OUTPUT")"
    umask 077
    tmp="${OUTPUT}.tmp.$$"
    cp "$OUTPUT" "$tmp"
    chmod 600 "$tmp"
    for key in N8N_WEBHOOK_SECRET N8N_CALLBACK_SECRET; do
      if ! grep -qE "^${key}=.+" "$tmp"; then
        printf '%s=%s\n' "$key" "$(hex 32)" >>"$tmp"
      fi
    done
    mv -f "$tmp" "$OUTPUT"
    ok "reusing existing secrets file $OUTPUT (added any missing installer keys)"
    exit 0
  fi
  mkdir -p "$(dirname "$OUTPUT")"
  umask 077
fi

if (( STDOUT )); then
  printf 'STUDIO_SECRET_KEY=%s\n' "$(secret key)"
  printf 'STUDIO_ENCRYPTION_KEY=%s\n' "$(b64key)"
  printf 'STUDIO_ADMIN_PASSWORD=%s\n' "$(secret password)"
  printf 'STUDIO_MANAGER_PASSWORD=%s\n' "$(secret password)"
  printf 'POSTGRES_PASSWORD=%s\n' "$(secret password)"
  printf 'N8N_ENCRYPTION_KEY=%s\n' "$(secret key)"
  printf 'RENDERER_TOKEN=%s\n' "$(secret key)"
  printf 'N8N_WEBHOOK_SECRET=%s\n' "$(secret key)"
  printf 'N8N_CALLBACK_SECRET=%s\n' "$(secret key)"
  exit 0
fi

tmp="${OUTPUT}.tmp.$$"
trap 'rm -f "$tmp"' EXIT
{
  printf 'STUDIO_SECRET_KEY=%s\n' "$(secret key)"
  printf 'STUDIO_ENCRYPTION_KEY=%s\n' "$(b64key)"
  printf 'STUDIO_ADMIN_PASSWORD=%s\n' "$(secret password)"
  printf 'STUDIO_MANAGER_PASSWORD=%s\n' "$(secret password)"
  printf 'POSTGRES_PASSWORD=%s\n' "$(secret password)"
  printf 'N8N_ENCRYPTION_KEY=%s\n' "$(secret key)"
  printf 'RENDERER_TOKEN=%s\n' "$(secret key)"
  printf 'N8N_WEBHOOK_SECRET=%s\n' "$(secret key)"
  printf 'N8N_CALLBACK_SECRET=%s\n' "$(secret key)"
} >"$tmp"
chmod 600 "$tmp"
mv -f "$tmp" "$OUTPUT"
trap - EXIT
ok "wrote secrets to $OUTPUT (mode 600); values were not printed."