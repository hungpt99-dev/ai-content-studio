# Competitive Gap Analysis — AI Content Studio

Date: 2026-12-28
Baseline: current repo (1235e0a). Competing AI content studios typically offer native scheduling, real publishing adapters, concurrent rendering/partial regeneration, analytics/cost, and agent APIs (MCP/CLI). This repo has a strong control plane but those differentiators are largely missing.

## Gap 1 — Social publishing
- Current: accounts/jobs/retries/logs; no adapter; jobs `blocked`; 409 approval/no-video.
- Needed: provider interface (validate/refresh/upload/publish/status/metrics), YouTube/TikTok OAuth, token refresh, upload/progress/status/retry/rate-limit/idempotency, external IDs/URLs/history, multiple accounts, approval enforcement.
- Status: MISSING/BLOCKED_BY_EXTERNAL_DEPENDENCY (platform credentials/app review). Mocked/sandbox tests only; never simulated live success.

## Gap 2 — Concurrent video rendering / partial regeneration
- Current: single renderer call, single-instance lock, deterministic placeholder bundle, no job queue/workers/partial regeneration.
- Needed: job manager/queue/workers/heartbeat/status/retry/cancel/timeout/priority/resource quotas/monitoring/logs; remote/local workers; persistent state; partial regeneration (scene/image/voice/subtitle/transition/full) with dependency tracking/version preservation; no large files in app memory; shared/object storage.
- Status: MISSING/MOCKED (placeholder).

## Gap 3 — Native scheduler
- Current: no scheduler; manual/n8n.
- Needed: one-time/recurring/cron/timezone/project/channel calendars/bulk/pause/resume/reschedule/cancel/missed recovery; automation rules; persistent definitions, locking/duplicate prevention, retries/history/audit.
- Status: MISSING.

## Gap 4 — Persistent analytics / cost
- Current: imported snapshots; no collection/ingestion; no cost tracking.
- Needed: social_accounts/published_posts/post_metrics/metric_snapshots/collection jobs/history/content_performance/production_costs; normalization/provenance/available metrics; historical snapshots; dashboards (overview/project/content/cost); content intelligence (correlation, no causation/auto-prompt changes).
- Status: MISSING/PARTIAL (snapshots only).

## Gap 5 — One-command deployment
- Current: installer/lifecycle/profiles/backup/restore implemented; Quick lifecycle verified; Production ACME/real domain, External repair, reboot, clean build not fully verified.
- Needed: finalize those verifications; pin versions; external services; production hardening; documentation.
- Status: PARTIALLY_IMPLEMENTED/VERIFIED_PARTIAL.

## Gap 6 — Public REST API v1
- Current: `/api` session-cookie endpoints only.
- Needed: `/api/v1` domains (projects/channels/workflows/executions/content/scripts/storyboards/videos/assets/approvals/publishing/schedules/analytics/costs/system), OpenAPI, API keys/scopes/project authorization/pagination/filter/sort/idempotency/errors/validation/rate limit/audit/versioning; no provider secrets.
- Status: MISSING.

## Gap 7 — MCP server
- Current: none.
- Needed: MCP SDK/protocol, stdio + Streamable HTTP, tools/projects/workflows/content/approvals/publishing/analytics/system, resources, prompts, auth/per-agent credentials/RBAC/audit, async execution IDs/status/cancellation, no SQL/shell/filesystem; publishing requires approval/authorized policy.
- Status: MISSING.

## Gap 8 — Webhooks
- Current: none.
- Needed: registration, HMAC signing, retries/history/failure diagnostics/replay/event versioning/idempotency; events for project/content/workflow/render/publishing/analytics.
- Status: MISSING.

## Gap 9 — CLI
- Current: none.
- Needed: `acs` commands via the public API (projects/workflows/content/render/publishing/analytics/system), auth, no duplicated business logic.
- Status: MISSING.

## Gap 10 — Admin UI completion
- Current: existing project/content/review/workflow/media/prompt screens; new areas not fully integrated.
- Needed: workflow studio, production center (partial regeneration/version comparison/cost), render center (queue/workers/progress/resources/failures/retry/cancel), publishing center, content calendar, analytics center, system administration; every control real.
- Status: PARTIAL.

## Gap 11 — AI provider management
- Current: server-side provider connections/usage snapshots; no unified provider registry/fallback/per-project/workflow selection/usage/cost/encryption beyond existing.
- Needed: pluggable LLM/image/TTS/STT/video/embeddings, multiple configs/models/health/usage/cost/fallback/per-project/workflow selection; no frontend secret exposure.
- Status: PARTIAL.

## Gap 12 — Cost/resource management and security/observability
- Current: some analytics snapshots/audit/RBAC; no cost tracking/budget alerts/estimates with provenance; limited structured logs/correlation/queue/worker monitoring; API keys/rate limiting for new APIs missing.
- Needed: cost per execution/video/project/provider/month, estimate vs actual, usage limits/alerts, source/method; RBAC/org/project isolation, API keys, encryption, OAuth, input validation, rate limiting, audit, redaction, webhook validation, SSRF/upload/media/backup protection; structured logs/correlation/queue/worker/health/readiness/metrics.
- Status: PARTIAL/MISSING for the new surface.

## External dependencies
YouTube/TikTok OAuth/app review/permissions; AI provider keys/billing; real domain/DNS/ACME; object/shared storage/remote workers; platform analytics APIs.
