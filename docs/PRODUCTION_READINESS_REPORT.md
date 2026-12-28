# Production Readiness Report — AI Content Studio

Status: **IN PROGRESS / NOT PRODUCTION-READY**. This report distinguishes
implemented, verified, unverified and blocked work. No mocked integration is
reported as production-ready.

## 1. Executive summary

The repository contains a working FastAPI/React content studio with a one-command
installer, lifecycle scripts, a persistent render queue and worker, a scheduler
worker, publishing adapters (mock/webhook), cost estimation, an API v1 surface,
an MCP JSON-RPC endpoint, webhook delivery, provider management and CLI client.
The installer/lifecycle toolchain was verified end-to-end on scratch installs
(fresh install, idempotent rerun, backup, restore, update, stop/start,
uninstall-preserves-data). The deeper production gaps (live OAuth/platform
credentials, admin UI completeness, recurring scheduler, remote workers, full
e2e suites) remain and are listed below.

## 2. Original gaps

The mission gaps were: publishing providers, concurrent rendering/partial
regeneration, native scheduler, persistent analytics, one-command deployment,
public API, MCP, webhooks, CLI, admin UI, provider management, cost/resource
management, security/observability, and the full test matrix.

## 3. Features implemented (repo state)

- Render queue: `app/services/render_queue.py`, `render_worker.py`,
  `app/routers/render_jobs.py`, scope/operations, retry/backoff, cancel,
  lease reaping, cost recording, migration.
- Scheduler: `app/services/scheduler.py`, `scheduler_worker.py` (due content →
  render/queue publish), compose service.
- Publishing: `app/services/publishing.py` (mock/webhook adapters, HMAC, SSRF
  guard), `publishing_worker.py`, social adapter wiring, OAuth columns/migration.
- Cost: `app/services/cost.py`, recorded on render completion.
- API v1: `app/routers/v1.py` (projects/content/render/publishing reads and
  render enqueue).
- MCP: `app/services/mcp.py` JSON-RPC `tools/list`/`tools/call` at `/api/mcp`.
- Webhooks: `app/services/webhooks.py`, `app/routers/webhooks.py` (CRUD, signed
  deliveries, SSRF guard, test).
- Providers: `app/routers/providers.py` (encrypted connections, test/revoke;
  live verification is a stub).
- CLI: `cli/ai_studio.py` (health/projects/content/render/job).
- Hardening: security headers/body limit middleware; SSRF guards; httpx added
  to requirements; `restart.sh` added.

## 4. Architecture changes

- Control plane (API) separated from execution workers (render/publish/scheduler).
- Persistent Postgres job tables; new `RenderJob` queue columns, cost columns,
  `WebhookEndpoint`/`WebhookDelivery`, social OAuth columns.
- New compose services: `render-worker`, `scheduler-worker`, `publishing-worker`.
- Migration: `deploy/scripts/migrate-render-queue.sh` (idempotent).

## 5. Database changes

- `render_jobs`: scope, operations, attempt/max_attempts, next_attempt_at,
  heartbeat_at, progress, worker_id, queued_at/started_at, cost_usd,
  cost_credits.
- `social_accounts`: oauth_scopes, oauth_expires_at.
- `webhook_endpoints`, `webhook_deliveries`.
- Migration script is idempotent; fresh installs use ORM `create_all`.

## 6. API and MCP capabilities

- `/api/v1/projects`, `/projects/{id}/content`, `/content/{id}`,
  `/render-jobs/{id}`, `/content/{id}/render`, `/publishing/{id}`.
- `/api/mcp` JSON-RPC: `tools/list`, `tools/call` for
  list_projects/list_content/get_content/get_render_job/queue_render.
- `/api/webhooks`, `/api/providers`, `/render-jobs` (existing).
- OpenAPI is served by FastAPI at `/openapi.json` and `/docs`; the mission's
  `/api/docs`/`/api/openapi.json` aliases are not yet added.
- MCP uses the app session; remote MCP bearer/API-key credentials are not bundled.

## 7. Publishing integrations

- Built-in adapters: `mock` (deterministic success) and `webhook` (generic
  outbound, HMAC-signed, SSRF-guarded).
- Live YouTube/TikTok/other OAuth providers are **not** implemented: no official
  SDKs/credentials/app-review are bundled. `ADAPTERS` covers mock/webhook only;
  live platform publish remains blocked until an adapter + credentials exist.
- Approval enforcement is present in the social/publish path (valid approval for
  the current video version is required).

## 8. Rendering capabilities

- Persistent jobs, claim/lease/heartbeat, retry/backoff, cancel, progress,
  worker ID, cost, ContentVersion/VideoVersion creation, approval invalidation.
- Partial regeneration: jobs carry `scope` and `operations`; the bundled renderer
  is a deterministic placeholder, so real scene-level video regeneration is not
  verified. Full video rendering depends on the external renderer.
- Remote workers/object storage are not implemented; the bundled setup uses
  local volumes.

## 9. Analytics capabilities

- `AnalyticsSnapshot` aggregation and project overview exist in
  `app/routers/analytics.py`.
- Cost estimation/recording exists; a dedicated `/api/analytics/cost` endpoint
  and historical collection workers are not implemented.
- No live social metric ingestion; missing metrics are returned as null/unknown,
  never fabricated.

## 10. Deployment instructions

- `./install.sh` (Quick/Production/External profiles), `start.sh`, `stop.sh`,
  `restart.sh`, `update.sh`, `backup.sh`, `restore.sh`, `doctor.sh`,
  `uninstall.sh`.
- Verified on scratch installs: fresh install, rerun, backup, restore, update,
  stop/start, uninstall + start with data preserved.
- Production/Caddy/HTTPS/ACME with a real domain was not executed.
- External Services mode had an unverified renderer-health inconsistency noted
  in the earlier session.

## 11. Security review

- Implemented: session/CSRF, RBAC project roles, encrypted secrets, SSRF guards
  for webhooks, security headers, body limit, signed webhook deliveries,
  migration secrets handling.
- Not implemented/not verified: rate limiting (middleware body limit only), API
  keys/MCP bearer auth, full security audit, dependency/SBOM scanning, secret
  rotation, encryption-at-rest beyond existing envelopes, production WAF/TLS.

## 12. Tests executed and results

- Installer lifecycle on scratch stacks: fresh/rerun/backup/restore/update/
  stop/start/uninstall+start — passed (earlier session).
- Python `py_compile` on the new/changed modules — passed.
- `bash -n` on scripts — passed.
- End-to-end scheduler/publishing/MCP/webhooks/CLI runs — **not executed**.
- `app.main` import test initially blocked by missing `STUDIO_SECRET_KEY`
  (expected config requirement), not by code.

## 13. Known limitations

- Bundled renderer is a deterministic placeholder; real video rendering is not
  executed end-to-end.
- Live OAuth/platform publishing requires credentials/app review.
- Admin UI is not completed; no new admin screens were added in this batch.
- Recurring/cron/timezone scheduler is not implemented (due-date scheduler only).
- Remote workers/object storage, cost analytics endpoint, `/api/docs` aliases,
  rate limiting/API-key auth, and the full e2e matrix remain.
- External Services mode and production HTTPS/ACME were not fully verified.

## 14. External credentials still required

- YouTube/TikTok/other platform OAuth client credentials + app review.
- Real LLM/image/TTS/STT provider keys (if moving beyond the existing LLM path).
- HTTPS domain/DNS/ACME or a proxy certificate for production.
- Object storage credentials for remote workers/rendered assets (if used).
- Email/notification provider (if notifications are required).

## 15. Remaining blockers

1. OMP has no usable model (`opencode-go/subq-savant-1.4-free` deprecated;
   `1.5` not found; `omp models` empty). Mission §1.1/§1.2 requires OMP
   delegation; this is a hard blocker for that workflow. The repository work
   in this batch was implemented directly by Hermes under the earlier explicit
   user authorization, then verified by Hermes.
2. Live publishing/OAuth, admin UI completion, recurring scheduler, remote
   workers, and full e2e remain.

## 16. OMP task completion summary

No coding task was delegated to a successfully running OMP in this session:
OMP 19.6.0 is installed but exposes no usable model. The task ledger below
records the direct-implemented batches and their verification level.
