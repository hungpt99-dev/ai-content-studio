#!/usr/bin/env bash
# Shared lifecycle helpers. Source after common.sh and load_install_env.

lc_env_value() {
  grep -E "^$1=" "$ENV_FILE" 2>/dev/null | head -n1 | cut -d= -f2- || true
}

lc_ensure_images() {
  local force="${1:-0}"
  local app_tag="ai-studio-studio-api:${IMAGE_TAG:-latest}"
  local renderer_tag="ai-studio-renderer:${IMAGE_TAG:-latest}"
  local need_app=1 need_renderer=0
  if [[ "$force" != "1" ]] && docker image inspect "$app_tag" >/dev/null 2>&1; then
    need_app=0
  fi
  if [[ "${RENDERER_MODE:-demo}" == "demo" ]]; then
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

lc_start_dependencies() {
  local -a started=()
  if [[ "${POSTGRES_MODE:-bundle}" == "bundle" ]]; then
    compose --profile bundle up --no-build -d postgres
    started+=(postgres)
  fi
  if [[ "${N8N_MODE:-bundle}" == "bundle" ]]; then
    compose --profile bundle up --no-build -d n8n
    started+=(n8n)
  fi
  if [[ "${RENDERER_MODE:-demo}" == "demo" ]]; then
    compose --profile demo up --no-build -d renderer
    started+=(renderer)
  fi
  if (( ${#started[@]} > 0 )); then
    local -a args=()
    local svc
    for svc in "${started[@]}"; do args+=(--service "$svc"); done
    "$APP_DIR/deploy/scripts/wait-for-services.sh" --timeout "${AI_STUDIO_WAIT_TIMEOUT:-180}" "${args[@]}" >/dev/null
  fi
}

lc_start_app() {
  compose up --no-build -d studio-api
  if [[ "${PRODUCTION_MODE:-0}" == "1" ]]; then
    compose --profile production up --no-build -d caddy
  fi
}

lc_health_args() {
  LC_HEALTH_ARGS=(--app-url "http://127.0.0.1:${APP_PORT:-8080}")
  if [[ "${RENDERER_MODE:-demo}" == "external" ]]; then
    LC_HEALTH_ARGS+=(--renderer-url "$(lc_env_value RENDERER_URL)")
  fi
  if [[ "${N8N_MODE:-bundle}" == "external" ]]; then
    LC_HEALTH_ARGS+=(--n8n-url "$(lc_env_value N8N_BASE_URL)")
  fi
}

lc_wait_ready() {
  local timeout="${1:-${AI_STUDIO_WAIT_TIMEOUT:-180}}"
  lc_health_args
  "$APP_DIR/deploy/scripts/wait-for-services.sh" --timeout "$timeout" --app-url "http://127.0.0.1:${APP_PORT:-8080}" >/dev/null
  "$APP_DIR/deploy/scripts/health-check.sh" "${LC_HEALTH_ARGS[@]}"
}

lc_stop_stack() {
  if [[ "${PRODUCTION_MODE:-0}" == "1" ]]; then
    compose --profile production stop caddy >/dev/null 2>&1 || warn "Caddy was not running"
  fi
  compose stop studio-api >/dev/null 2>&1 || warn "studio-api was not running"
  if [[ "${RENDERER_MODE:-demo}" == "demo" ]]; then
    compose --profile demo stop renderer >/dev/null 2>&1 || warn "renderer was not running"
  fi
  if [[ "${N8N_MODE:-bundle}" == "bundle" ]]; then
    compose --profile bundle stop n8n >/dev/null 2>&1 || warn "n8n was not running"
  fi
  if [[ "${POSTGRES_MODE:-bundle}" == "bundle" ]]; then
    compose --profile bundle stop postgres >/dev/null 2>&1 || warn "postgres was not running"
  fi
  info "stack stopped; volumes/data were preserved."
}

lc_profile_args_for() {
  # Prints the compose profile flags needed to start/stop a given service.
  local svc="$1"
  case "$svc" in
    postgres|n8n)
      if [[ "$svc" == postgres && "${POSTGRES_MODE:-bundle}" == "bundle" ]]; then printf '%s\n' "--profile bundle"; fi
      if [[ "$svc" == n8n && "${N8N_MODE:-bundle}" == "bundle" ]]; then printf '%s\n' "--profile bundle"; fi
      ;;
    renderer)
      if [[ "${RENDERER_MODE:-demo}" == "demo" ]]; then printf '%s\n' "--profile demo"; fi
      ;;
    caddy)
      if [[ "${PRODUCTION_MODE:-0}" == "1" ]]; then printf '%s\n' "--profile production"; fi
      ;;
  esac
}