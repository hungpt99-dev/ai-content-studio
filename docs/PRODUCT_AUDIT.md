# Product Audit — AI Content Studio

Date: 2026-12-28
Scope: current repository at `main` (commit 1235e0a), including the installer/lifecycle work and the prebuilt React SPA.
Classification: IMPLEMENTED, PARTIALLY_IMPLEMENTED, MISSING, BROKEN, MOCKED, BLOCKED_BY_EXTERNAL_DEPENDENCY.
Rule: mocked integrations are never production-ready.

## Product hierarchy
Organization → Users/Roles → Projects (Brand, Channels, AI Providers, Prompt Library, Workflows/versions/executions, Content/scripts/storyboards/scenes/media/video versions/approvals, Publishing, Analytics, Cost).

## Capability audit

### Implemented and smoke-tested
- Multi-project production: projects, members/roles, brand/project settings, media, social accounts, provider connections.
- Versioned content: content items, scripts, storyboards, versions, restore, duplication, archive, approval binding.
- Workflow orchestration: templates/versions, ordered stages, execution history, retry/cancel, logical workflow edits (not n8n JSON).
- Review/approval: review queue, video playback, comments, decisions, approval invalidation on content changes.
- Media/assets: upload, licenses, replace, assign, archive, rendered video versions, QC reports.
- Prompt library: versions, restore, duplicate, archive, test, stage assignment.
- Publishing intent: social accounts, publishing jobs, retries, logs; jobs remain `blocked` without approval/platform adapter.
- Operations: audit events, analytics snapshots, provider connections, system status, server-side RBAC, session cookie/CSRF.

### Deployment / installer
- `install.sh` with Quick/Production/External profiles, secrets generation (0600), data dirs/network, schema/seed, health wait, summary.
- `start/stop/restart/update/backup/restore/doctor/uninstall`, data preservation, pre-update backup/rollback tag, restore safety backup, read-only doctor, non-destructive uninstall.
- Verified on a scratch host: fresh Quick install, idempotent rerun, update, backup/restore, stop/start, uninstall preserving data, existing idle network reuse, interrupted-install rerun repair, port/insufficient-disk preflight refusals.
- Not fully verified: Production Caddy/ACME/real domain, External shared-network renderer health-check repair, reboot persistence, clean-environment renderer build.

### Partial / mocked
- Bundled renderer: deterministic placeholder video (fixed short clip), not generative rendering. The live homelab renderer is the real integration.
- Publishing: no YouTube/TikTok adapter; jobs stay `blocked`; 409 approval/no-video paths verified.
- Analytics: imported snapshots only; no collection/ingestion job.
- Rendering: single-instance render lock; no worker pool/queue/partial regeneration/remote workers.
- Scheduler: no native scheduler; manual/n8n-driven only.

### Missing / blocked
- REST API v1, OpenAPI `/api/v1`, MCP server/tools/resources/prompts, webhooks, CLI, API-key auth/scopes/rate limiting.
- Concurrent/remote rendering workers, persistent job queue, worker heartbeat, partial regeneration, version comparison, resource quotas/monitoring.
- Native scheduler (one-time/recurring/cron/timezone/missed jobs/recovery), automation rules.
- Persistent analytics collection, metric normalization/historical snapshots, cost tracking/budget alerts, content intelligence.
- Admin UI completion for the new areas (workflow studio/render/publishing/calendar/analytics/system administration) beyond the existing screens.
- Unified AI provider management/fallback/usage/cost; OAuth/token refresh for publishing platforms.
- Security/observability gaps: API-key management, audit for new operations, structured logs/correlation/queue/worker monitoring (partial existing audit/logs).

## External dependencies that cannot be bundled
- YouTube/TikTok OAuth/app review/permissions and live credentials.
- LLM/TTS/image/video provider credentials and billing.
- Real domain/DNS/ACME for Production HTTPS.
- Object/shared storage or remote worker infrastructure for scaling.
- Platform analytics data and provider APIs.

## Preservation notes
Existing project/content/workflow/prompt/media/approval/user data and the existing `/api` contracts were preserved by the deployment work; schema changes are additive/manual (`create_all`, not Alembic).
