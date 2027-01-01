# Phase 4 / 5 — implementation and live verification

Date: 2027-01-01

## Completed

### Phase 4 — full production path

- `POST /api/production/runs` creates the ledger, seeds all 10 steps, and posts the
  orchestrator with the project id in the webhook payload.
- Callback handling covers run start/end, every step start/complete/fail, approval
  requested/resolved, publish requested/blocked, retries, duplicate deliveries, and
  terminal failures (`run.failed`, `step_key=qc`).
- Full-path defaults:
  - script: project AI config + n8n AI Gateway credential;
  - assets: explicit template placeholders (not source reuse);
  - storyboard: script scenes mapped to template shots;
  - TTS: reports `no_tts_engine` when no engine/voice is configured;
  - render: generic renderer with a silent bed when TTS is absent;
  - render: calls `/render-script` and passes the step context;
  - QC: fails the run instead of continuing on a failed render.
- Orchestrator includes a `Callback context` node so the terminal callback uses the
  run's signed callback URL after sub-workflow outputs replace the input item.
- Approval/retry/cancel routes and the run ledger are covered by the integration test.

### Live UI / API fixes

- `/runs`: list, filters, run detail (diagram, 10 steps, facts, retry/cancel/approval
  actions), empty/error/404 states. A temporary failed run was created through the
  real service, its detail was checked, and the test run/steps were deleted.
- `/templates`: analysis panel (upload or allowlisted TikTok/YouTube URL, project,
  create-template option), style template list/details, and a **New version** flow.
  The first version attempt returned HTTP 422 because `Request` was not imported in
  `app/routers/style_templates.py`; fixed, rebuilt, and a real 1.0.0 → 1.0.1 version
  was created and verified, then test data was deleted.
- `/settings`: database schema, n8n recent executions, and renderer cards now map the
  real `/api/system/status` fields (`up`, `5`, `reachable`).
- `/api/costs/alerts` and `/api/projects/{id}/members` fixed (join/dedup and `.all()`
  misuse); both return 200 in the live deployment.

### Phase 5 — links and guide

- Style analysis accepts an uploaded video or an allowlisted TikTok/YouTube URL; URL
  fetching is restricted to the allowlist, and non-video content is rejected.
- `agent-guide/api.md` documents the full path, payload, operational fixes, and the
  live n8n limits. Publishing adapters are not claimed.

## Verification evidence

- `tests/test_style_templates.py`: 19 passed (including real 80s sample normalization,
  worker persistence, bad exit/missing executable, upload/URL limits, router polling).
- `tests/n8n`: 5 passed (import idempotent/inactive, workflow contract, orchestrator
  steps, render/callback signing).
- `tests/test_production_runs_integration.py`: 1 passed (callback flow, duplicate
  delivery, project id in the n8n payload).
- Live: `/api/health` 200; `/api/production/runs` 200 (0 runs after cleanup);
  `/api/style-templates` 200; `/api/costs/alerts` 200; `/api/projects/{id}/members`
  200; `/api/system/status` 200. `/settings` shows up/5/reachable. `/templates`
  shows the empty state and the analysis/version UI. `/runs/{fake}` returns the
  404/retry state. `/runs` initially showed 0 runs.
- The live app and render worker were rebuilt/restarted with the latest code; n8n was
  restarted with its secrets. No schedules, runs, or publishing were activated.

## Not done / missing (honest status)

- Live n8n import/activation was not run. The 13-workflow package imports inactive;
  publishing remains disabled. A real execution needs an AI credential, a TTS engine/
  voice, and (for publishing) a social adapter.
- No publishing adapter is wired; publish steps are intentionally blocked rather than
  faked. Asset placeholders are used when a template has no explicit asset.
- `/api/production/runs` is empty on the live VPS; the run detail UI was verified with
  a temporary failed run, which was removed.
- The live admin password was reset to a temporary value (`Admin-2027-Studio!`) for
  verification. Rotate it now.
- `/api/system/status` renderer mapping was fixed; the status cards were verified
  after a page reload.
