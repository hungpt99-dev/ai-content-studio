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

## Phase 1/3 additions (2026-12-31, branch `phase-1-5-n8n-studio`, uncommitted)

| ID | Task | Owner | Status | Evidence |
| --- | --- | --- | --- | --- |
| T-P1-01 | Production run ledger + HMAC callbacks + decision/retry/cancel | Hermes | IMPLEMENTED | `app/models_runs.py`, `app/services/n8n_runs.py`, `app/routers/production_runs.py`; `tests/test_production_runs_integration.py` passes end-to-end with signed callbacks, duplicate delivery no-op, render version creation, approval invalidation, terminal states. App imports with 25 routes. Integration needs a test DB and pytest; app container lacks pytest. |
| T-P1-02 | 13-workflow n8n package + idempotent import | Hermes | IMPLEMENTED | `n8n/` (manifest, 13 JSONs, import/build, README); `pytest tests/n8n` → 5 passed (import idempotency, contract, orchestrator wiring, callback HMAC). Dry-run verified; live import/activation not run. |
| T-P1-03 | Review queue/approval fixes (latest version, supersession, self-approval block, retry stage rows) | Hermes | IMPLEMENTED | `app/routers/review.py`, `app/routers/workflows.py`; integration/unit pass. Legacy live `/approvals` UI not re-browsed after the fix. |
| T-P3-01 | Style-template analysis-only path (rea-video decompose, spec/shots/unknowns, persistence) | Hermes | IMPLEMENTED | `app/services/analysis.py`, `app/routers/style_templates.py`, additive models; 19 tests pass; real 80 s sample analyzed to 1 `code_render` shot, 140 OCR captions, 3 unknowns, degraded without VLM. Live UI not wired. |
| T-P2-01 | Runs list/detail UI + Work/Create/System nav | Hermes (frontend subagent failed; partial changes) | IN_PROGRESS / VERIFIED (build only) | `frontend/src/runs.tsx`, `App.tsx`, `shell.tsx`, `studio-data.tsx`, `ui.tsx`, `libs.tsx`; `npm run build` passes. Browser/overflow/375 checks not completed; live app not redeployed. |
| T-UI-002 | Style analysis panel on Templates page | Hermes | IMPLEMENTED (build only) | `frontend/src/libs.tsx` upload/URL → analyze → poll → detail; build passes. Live browser not run. |
| T-GUIDE-001 | Agent guide for style templates/production runs/n8n | Hermes | IMPLEMENTED | `agent-guide/SKILL.md`, `api.md`, `workflows.md`, `errors.md`, `n8n/README.md`, `docs/N8N_PRODUCTION_RUNS.md`. |

### Known gaps after Phase 1/3

- `/api/costs/alerts` and `/api/projects/{id}/members` still return 500 in the legacy API.
- The built-in renderer is a fixed Top 5 demo; no arbitrary script/template rendering.
- No AI/TTS credentials in n8n; no real full-path or publishing execution.
- Live n8n import/activation, deploy, and UI browser checks were not run (no approval/deploy).
- `/api/production/runs` is not mounted in the deployed image yet; the running app still serves
  the pre-change build/backend. Test against `/tmp/newcode`/disposable DB, not live.
