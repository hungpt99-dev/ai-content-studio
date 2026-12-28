# Architecture Audit — AI Content Studio

Date: 2026-12-28
Scope: repository at `main` (1235e0a).

## Current architecture
- Modular monolith: FastAPI control plane (`app/`) + React/TypeScript SPA (`frontend/src`, prebuilt `frontend/dist`).
- PostgreSQL (`n8n_content`, schema `studio`) stores metadata/paths/hashes; media under `DATA_DIR/media`, renders under `RENDERS_DIR`; n8n metadata read from SQLite; renderer returns video/QC.
- Logical workflows: templates/versions/stages/executions; execution state in Postgres; rendering via the renderer; n8n optional/advanced integration.
- Auth: session cookie + CSRF; RBAC (owner/admin/manager/editor/reviewer/viewer) + project membership; provider credentials server-side.
- Deployment: Docker image (python:3.12-slim + ffmpeg/libgomp, uvicorn :8000), Compose profile stack (studio-api, bundled postgres/n8n/demo renderer, optional caddy), installer/lifecycle scripts, Tailscale/private-by-default in the author's setup.
- Data: projects/content/versions/media/approvals/render jobs/publishing jobs/audit/analytics snapshots; no Alembic (create_all + additive changes).

## Strengths
- Clear control-plane/data-plane split; no duplicate rendering/publishing in the app.
- Version/approval binding; idempotent seed; validated preflight/secrets/data preservation.
- Installer/lifecycle implement Quick/Production/External and backup/restore; scratch verification passed for the Quick lifecycle.

## Gaps / risks
- Render path is single-instance (lock/queue or fail); no worker pool/partial regeneration/remote workers; bundled renderer is a placeholder.
- No native scheduler; no API v1/MCP/webhooks/CLI/API-key auth; no analytics collection/cost tracking.
- Publishing adapters absent; OAuth/token refresh/retry/idempotency not implemented.
- No Alembic; schema evolution is manual/additive; migration/rollback testing limited.
- Production Caddy/ACME/real-domain, external shared-network repair, and reboot persistence not verified in this environment.
- Observability/security for new operations (API keys, structured logs/correlation, queue/worker monitoring) not implemented.
- Frontend build toolchain/lockfile not in this export; UI is a prebuilt SPA.

## Target architecture (mission)
- Control plane monolith + independently deployable render workers; persistent job queue; worker heartbeat/status; retry/cancel/timeout/priority; partial regeneration with asset dependency tracking.
- Native scheduler with persistent schedules, distributed locking/duplicate prevention, timezone/missed-job recovery, execution history/audit.
- Publishing provider interface (validate/refresh/upload/publish/status/metrics), OAuth/token refresh, retry/rate-limit/idempotency, approval enforcement, external IDs/URLs/history.
- Analytics collection workers, normalized metrics, historical snapshots, dashboards, cost tracking/estimates with provenance.
- REST API v1/OpenAPI/MCP (stdio + Streamable HTTP)/webhooks/CLI; API keys/scopes/RBAC/audit; async execution IDs/cancellation.
- Admin UI for the new areas; unified provider management/fallback/usage/cost; security/observability.
