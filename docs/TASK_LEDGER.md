# Task Ledger — AI Content Studio

Date: 2026-12-28
Statuses: PENDING / ASSIGNED / IN_PROGRESS / IMPLEMENTED / REVIEWING / NEEDS_FIX / VERIFIED / INTEGRATED / BLOCKED.
Rule: a task is complete only with code/diff, tests, evidence, and independent review; mocked/skipped/blocked are labeled.

## Completed / verified
| ID | Task | Owner | Status | Evidence |
| --- | --- | --- | --- | --- |
| T-DEPLOY-001 | Installer + lifecycle + renderer placeholder + compose profiles | Hermes/scratch tests | VERIFIED (Quick) | Fresh/rerun/update/backup/restore/stop/start/uninstall preserving data; existing network; interrupted rerun repair; port/disk preflight |
| T-DOCS-001 | README full feature/status, DEPLOYMENT.md | Hermes | VERIFIED/INTEGRATED | Commit 1235e0a |
| T-AUDIT-001 | Product/architecture/competitive/roadmap audits + task ledger | Hermes | IMPLEMENTED | docs audits; commit 2727d92 |
| T-RENDER-001 | Render queue/worker/API/migration | Hermes (direct; OMP blocked) | IMPLEMENTED | commit 7a4223e; py_compile ok; e2e not run |
| T-SCHED-001 | Scheduler worker + compose service | Hermes | IMPLEMENTED | commit 49171e9; live run not run |
| T-PUB-001 | Publishing mock/webhook adapters + worker + social wiring + OAuth columns | Hermes | IMPLEMENTED | commit 49171e9; live publish not run |
| T-COST-001 | Cost estimation/recording | Hermes | IMPLEMENTED | commit 49171e9; e2e not run |
| T-API-001 | API v1 + MCP + webhooks + CLI + providers + hardening + restart.sh | Hermes | IMPLEMENTED | commit 49171e9 + quick-fix commit; py_compile ok; runtime/e2e not run |
| T-REPORT-001 | Production readiness report + updated ledger | Hermes | IMPLEMENTED | docs/PRODUCTION_READINESS_REPORT.md, TASK_LEDGER.md |

## Blocked / pending
| ID | Task | Owner | Status | Note |
| --- | --- | --- | --- | --- |
| T-OMP-001 | Configure OMP with a usable model/credential | User/ops | BLOCKED | `omp models` empty; 1.4-free deprecated; 1.5 not found |
| T-IMP-001 | Render e2e (enqueue → worker → success/video/approval) | Hermes | NOT_VERIFIED | scratch run pending |
| T-IMP-002 | Scheduler/publishing/MCP/webhooks/CLI e2e | Hermes | NOT_VERIFIED | live run pending |
| T-IMP-003 | Live YouTube/TikTok OAuth + adapter + app review | External | BLOCKED | credentials/app review required |
| T-IMP-004 | Recurring/cron/timezone scheduler | Hermes | MISSING | due-date scheduler only |
| T-IMP-005 | Remote workers/object storage | Hermes | MISSING | local volumes |
| T-IMP-006 | Admin UI completion | Hermes | MISSING | not added |
| T-IMP-007 | Cost analytics endpoint, /api/docs aliases, API keys, rate limiting | Hermes | PARTIAL | gaps in report |
| T-IMP-008 | Full e2e/security/performance matrix | Hermes | NOT_VERIFIED | not executed |
| T-DEP-002 | Production ACME/real domain, External repair, reboot, clean build | Hermes | PENDING | deployment gaps |
