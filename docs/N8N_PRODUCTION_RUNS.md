# n8n production runs and callbacks

## Role split

- **Studio** owns the run ledger, content/template versions, permissions, budgets,
  approval decisions and publish authorization.
- **n8n** owns the production steps (analyze, research, script, assets, storyboard,
  TTS, render, QC, approval wait, publish) and calls Studio for results.
- The app never executes an AI/video step and never accepts an approval or publish
  authorization from a callback.

## Run lifecycle

`POST /api/production/runs` (project editor+) creates a `production_runs` row with a
`queued`/`running` status, seeds the ten-step ledger, and calls the n8n webhook
`N8N_RUN_WEBHOOK` (default `/webhook/pipeline-run`) with the run token, content/template
IDs, topic, assets and callback URL. If the webhook fails or secrets are missing, the run
is marked `failed` with an error; it is never left `running` silently.

`GET /api/production/runs` and `GET /api/production/runs/{id}` return the run, its steps,
and the last 100 callback deliveries. `POST .../decision` is the only way to approve or
reject a render (reviewer/editor/manager/owner, not the author). `POST .../retry` and
`.../cancel` create a new attempt or cancel the run; old attempts remain in history.

## Callback contract

n8n POSTs to `/api/n8n/callbacks/{token}` with:

```
X-Studio-Token: <N8N_WEBHOOK_SECRET>
X-N8N-Timestamp: <unix seconds>
X-N8N-Signature: sha256=<hex HMAC-SHA256(secret, timestamp + "." + raw_body)>
```

`callback_secret` is `N8N_CALLBACK_SECRET`. The body includes `event`, `run_id`,
`attempt`, `step_key`/`order_index`, `status`, optional `output`, `error`, `cost_usd`,
`n8n_execution_id` and a unique `delivery_id`.

Events: `run.started`, `step.started`, `step.completed`, `step.failed`,
`approval.requested`, `approval.resolved`, `publish.requested`, `publish.result`,
`run.completed`, `run.failed`, `run.cancelled`.

Callbacks are de-duplicated by `delivery_id`; repeats return HTTP 200
`{"duplicate": true}` and do not mutate state. Invalid signatures return HTTP 401.
`step.completed` with a `render` output under `/opt/top5-render/renders/` creates a new
content/video version and invalidates active approvals. `publish.requested` is recorded as
`blocked` because no social adapter is enabled; publishing requires an explicit Studio
decision plus a configured adapter.

## Approval is Studio-side

n8n may report `approval.requested`, but the decision must come from
`POST /api/production/runs/{id}/decision`. The endpoint rejects self-approval, requires a
video version, invalidates prior approvals for that version, and stores the decision in
`approval_records`. `approval.resolved` only records that n8n resumed; it cannot invent an
approval.

## Tests

Unit: `tests/test_n8n_runs_unit.py` (HMAC/replay window/body binding).
Integration: `tests/test_production_runs_integration.py` uses the `n8n_content_test`
database, stubs the n8n webhook, sends a signed run/step/approval/publish sequence,
asserts a duplicate delivery is a no-op, and asserts a new render version invalidates
old approvals.

Run with the app container's Python (which has the app dependencies):

```
docker exec ai-studio python3 -m pytest tests/test_n8n_runs_unit.py -q
```

The app container may not have `pytest` installed; install it in a disposable test
environment (`pip install pytest`) or run the test with the project's dev environment. The
integration test uses the disposable `n8n_content_test`/`studio_test` database and stubs the
webhook; it does not require live n8n or n8n credentials.

## n8n package

`n8n/` contains the 13-workflow package (orchestrator, 10 step subworkflows,
callback signer, error workflow), `manifest.json`, `import.py`, and `README.md`. The import
is dependency-first, resolves sub-workflow placeholders, refuses unresolved placeholders, and
is idempotent (second run: `0 workflow(s)`). It imports workflows inactive and never activates
them. `tests/n8n` covers import idempotency, the 13-workflow contract, orchestrator wiring,
and callback HMAC/replay/tamper: **5 passed**.

The full path is default: script uses the project AI config and the n8n `AI Gateway`
credential, assets are explicit template placeholders, storyboard maps script to template
shots, TTS reports `no_tts_engine` (silent bed), render calls `/render-script`, and QC fails
the run via `run.failed` rather than continuing. Publishing remains disabled. Live n8n
import/activation was not run in this session.
