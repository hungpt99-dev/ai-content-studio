# Implementation Roadmap — AI Content Studio

Date: 2026-12-28
Baseline: 1235e0a. Sequencing adapts to audit findings; preserve existing data/contracts; modular monolith + independent workers; no fake capabilities.

## Phase 0 — Audit/foundation (this milestone)
- Product/architecture/competitive/roadmap audits (done in this milestone), task ledger, README full-feature/status, DEPLOYMENT.md.
- Remaining: finalize deployment verification (Production ACME/real domain, External repair, reboot, clean renderer build).

## Phase 1 — Core production reliability
1. Render job manager: persistent jobs/queue, workers, heartbeat/status, retry/cancel/timeout/priority, progress/logs/failure diagnostics, graceful shutdown/recovery.
2. Worker packaging (local Docker/remote), resource limits/monitoring, concurrency configurable, shared/object storage.
3. Partial regeneration: scene/image/voice/subtitle/transition/full; dependency/invalidation/version preservation; asset tracking.
4. Observability: structured logs/correlation/render job logs/queue/worker metrics/health/readiness.
Acceptance: jobs survive restart; duplicate prevention; worker restart/failure; concurrent jobs; partial regeneration regression; tests.

## Phase 2 — Native scheduler
Persistent schedules (one-time/recurring/cron/timezone/project/channel calendars), automation rules, pause/resume/reschedule/cancel/missed recovery, locking/duplicate prevention, retries/history/audit. Acceptance: restart recovery, timezone, duplicate prevention, missed jobs, tests.

## Phase 3 — Publishing platform
Provider interface, YouTube/TikTok OAuth/token refresh, upload/progress/status/metrics, retry/rate-limit/idempotency/external IDs/URLs/history/multiple accounts, approval enforcement, error recovery. Sandbox/mocked tests until live credentials; document app review/permissions. Acceptance: lifecycle tests, duplicate prevention, failure recovery, no simulated success.

## Phase 4 — Analytics / cost
Persistent metrics/snapshots/collection jobs/content performance/production costs; normalization/provenance/missing metrics; dashboards (overview/project/content/cost); content intelligence (correlation only, no auto-prompt changes). Acceptance: collection/normalization/history/aggregation/missing/failure tests, cost provenance.

## Phase 5 — Agent platform
REST API v1 + OpenAPI; MCP server (stdio + Streamable HTTP) with tools/resources/prompts; webhooks; CLI; API keys/scopes/RBAC/audit/rate limiting; async execution IDs/cancellation; project isolation; no secrets/SQL/shell/filesystem. Publishing requires approval/authorized policy. Acceptance: auth/authz/tool discovery/execution/isolation/async/cancellation/rate-limit tests.

## Phase 6 — Admin UI
Workflow studio, production center (partial regeneration/version comparison/cost), render center, approval center, publishing center, content calendar, analytics center, system administration; real controls/integration. Acceptance: E2E every control, no placeholders/fake metrics.

## Phase 7 — Deployment
Compose consolidation/pinned images, finalize profiles/external/production, lifecycle/backup/restore/health/doctor/uninstall, install/refresh/reboot verification, security hardening. Acceptance: fresh/restart/update/backup/restore/disk/port/existing volume/data preservation tests.

## Phase 8 — Hardening
Security audit, integration/E2E/performance tests, docs, production readiness report, task ledger closure, known limitations/external credentials/blockers. Acceptance: all achievable criteria; honest skipped/mocked/blocked labels.

## Task ledger (summary)
- DEPLOY: implemented/verified Quick lifecycle; production/external/reboot/clean build pending.
- DOCS: README/DEPLOYMENT/audits/ledger (this milestone).
- IMP-001 render job manager/partial regeneration (Phase 1, highest priority after audit).
- IMP-002 scheduler (Phase 2), IMP-003 publishing (Phase 3), IMP-004 analytics/cost (Phase 4), IMP-005 API/MCP/webhooks/CLI (Phase 5), IMP-006 admin UI (Phase 6), IMP-007 hardening (Phase 8).
