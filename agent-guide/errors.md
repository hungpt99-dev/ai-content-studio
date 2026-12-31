# AI Content Studio — errors

Read this when a call fails. First identify the envelope and the code, then use "what it means /
next step / stop and ask". Codes are stable; HTTP statuses can vary by route (a handler may
return 409 where you expect 400), so match on `code` when present.

## How to read a failure

- `401 {"detail":{"code":"unauthenticated"}}` / `invalid_credentials` → not logged in or wrong
  password. Log in again; do not retry in a loop.
- `403 {"detail":{"code":"project_access_denied"}}` → valid session, not a member of that
  project (or below the required role). Ask a project admin to add you with the right role.
- `404 {"detail":{"code":"content_not_found"}}` / `project_not_found` / `video_not_found` →
  wrong id, wrong project, or the object does not exist. Verify ids with the parent resource;
  do not guess UUIDs.
- `409` → the current state prevents the action (approval, version, status, duplicate).
  Re-read the resource before changing anything.
- `422` → your body/query/type is wrong (FastAPI validation). `detail` is a list of
  `{loc, msg, type}`; fix the field, do not retry the same payload.
- `500 {"code":"internal_error"}` → server-side bug. It may have partially succeeded. Check for
  the side effect before retrying (recipe 4), and report it with the request path and payload
  (minus secrets).

Stop and ask a human when: the same non-transient error repeats after one documented remedy;
you need to approve your own content, change users/providers/settings, or spend money without
an approval; a create may have happened and you cannot tell whether it did; or the error
leaves data in an inconsistent state (e.g. a video exists but its job is failed).

## Authentication and session

| Code / status | Meaning | Next step | Stop? |
| --- | --- | --- | --- |
| `401 invalid_credentials` | Wrong email/password, or the account is deactivated | Check credentials from the environment; try the account's current password once. Do not brute force. | No (but ask admin if repeated) |
| `401 unauthenticated` / `session_invalid` | No/invalid/expired `studio_session` cookie (12 h TTL) | Log in again and restart the request. If it happens repeatedly, the cookie jar/agent is not persisting the session. | No |
| `401` on `/api/auth/me` with a fresh cookie but wrong app instance | Session exists only on the instance that issued it | Use the same base URL/instance. | No |
| `403` on any write with a valid session | CSRF is not enforced today, so this is a role/ownership denial, not a missing token | Check the role: viewer can read; editor needs editor; manager for workflows/publishing/members; admin/owner for users/providers. | No, unless the action is in the safety list (then ask) |
| `201` with no `X-CSRF-Token` | CSRF header is not enforced (Gap 7) | Send it anyway; report the missing enforcement. | No |

## Content and scripts

| Code / status | Meaning | Next step | Stop? |
| --- | --- | --- | --- |
| `400 content_id_required`, `400 content_not_in_project` | Execute/regenerate used a content id that is missing or belongs to another project | Re-read the content id from `/api/content?project_id=`; do not reuse an id from a different project. | No |
| `403 project_access_denied` on content create/read | You are not a member of the project, or your role is too low | Ask a project manager to add you (viewer/editor). | No |
| `404 content_not_found` | Content id does not exist or is not visible | Verify with `/api/content/{id}` from a user who can see the project. | No |
| `409 approved_content_requires_confirmation` | You are replacing an approved script without `confirm_replace_approved` | Decide with the human owner: either keep the approved version (do not edit) or include `confirm_replace_approved: true` and expect new review. | Yes if the content was already approved and the change is not authorized |
| `409 ai_provider_unavailable` | Section regenerate needs a project prompt + AI config with a provider key; none is configured | Configure AI Configuration (manager) or use script editing/`full` regenerate when a renderer is available. | No, but do not loop retries |
| `409 ai_generation_failed` / `502 unexpected_ai_output` | Provider returned an error or a non-list/non-JSON payload | Check provider logs/key; retry once after fixing config, not automatically. | Yes if repeated or the output is used |
| `409 version_conflict` / `422` on `confirm_version` | The version guard is broken (str vs int) | Omit `confirm_version` for decisions; for restores, still send `{"confirm": true}` (boolean, different field). | Yes if you cannot verify the version |
| `409 content_already_archived` / similar | Content is archived | Unarchive is not exposed; use a new content item or ask a human. | Yes |
| `404 test_run_not_found` | Test Studio run id is wrong/finished | List runs for the project; do not guess. | No |
| `502 render_failed` (regenerate full/video) | Renderer could not produce the video | Read the job/render error; fix renderer/provider; check for a partial video before retrying. | Yes if repeated or a human depends on the asset |

## Workflows and executions

| Code / status | Meaning | Next step | Stop? |
| --- | --- | --- | --- |
| `400 workflow_template_unavailable` | Project creation (or workflow setup) hit the `WorkflowVersion.status` bug (Gap 1) | Apply the model fix/restart, or use an existing project/workflow. | Yes if you cannot fix it and need a new project |
| `400 status` / `500 internal_error` on project create/duplicate/workflow GET/execute | Same missing column, surfacing as 500 on some routes | Apply Gap 1; check the app log for `WorkflowVersion`. | Yes until fixed |
| `409 workflow_not_active` | The current workflow **version** is not active (header activation alone is insufficient) | Approve and activate the version: `POST /api/workflows/{wid}/versions/{n}/approve` then `/activate`. | No |
| `409 version_not_approved` | You tried to activate a version that is only `draft` | Approve the version first (manager). | No |
| `400 stage_not_found` | `from_stage` is not in the workflow version | Read the stage keys from the workflow/version and retry. | No |
| `400 content_id_required`, `400 content_not_in_project` | Execute body missing/mismatched content | Use a content id from that project. | No |
| `202 status: failed` / execution `failed` | A stage failed (see render/publishing rows) | Read `execution.error` and the stage; use recipe 4. Do not retry blindly. | Yes if the cause is unknown |
| `400 not_cancellable` | Cancel on an **awaiting** or **succeeded** execution (not queued/running) | Re-read status; if it is awaiting approval, resume after approval instead. | No |
| `200 cancelled` on a **failed** execution | Cancel accepts failed executions and rewrites them (stage `cancelled`, attempt incremented, error cleared) — it mutates history (Gap 18) | Decide whether that is wanted; if not, treat the cancel as a state change and re-read the execution. Do not assume it was refused. | Yes if the history matters |
| `400 no_failed_stages` | Retry-failed on an execution with no failed stage | Use a fresh execute instead (retry-failed is broken anyway). | No |
| `200 ok` from `/retry-failed` but the new execution has no stages | Broken retry (Gap 5) — it did nothing | Ignore it; re-execute the workflow and verify a new execution with stages. | Yes if you relied on the retry having run |
| `500 execution_failed` | The execute handler raised after creating an execution | Re-read the execution; it may be failed/paused. Check for a created execution before retrying. | Yes if status is unknown |

## Render jobs

| Code / status | Meaning | Next step | Stop? |
| --- | --- | --- | --- |
| `409` queue error on create | A job for the content/version is already active (queued/running) | Reuse that job id; do not enqueue a second. | No |
| New job id after a failed job | Expected: failed jobs do not block a new one | Track the new id; check for duplicate running jobs. | Yes if you see two running jobs |
| `failed` with `error: AttributeError("'ContentItem' object has no attribute 'org_id'")` | The worker committed the video but crashed recording costs (Gap 8) | Treat the video as the deliverable; verify `GET /api/content/{id}` → `videos`. Do not retry blindly (it can create another version). Report the bug. | Yes for cost/reporting; the asset may be usable |
| `failed` with `renderer_unreachable` / DNS/connection | Renderer worker or renderer service down | Fix/restart the renderer; wait; then enqueue a new job. | No |
| `502 provider_unreachable` / `provider_test_failed` | AI/provider endpoint unavailable or rejected the test | Check the provider URL/key; do not retry blindly. | Yes if the content depends on it |
| `403 invalid_or_expired_token` | Signed download token expired or wrong | Re-fetch the video object for a fresh download URL. | No |
| `413 file_too_large` | Media upload over the configured limit | Split/compress the file or ask a human about the limit. | No |
| `500` / connection reset on `GET /api/publishing/{id}/logs` | Known bug reading `metadata` instead of `event_metadata` (Gap 6) | Use the job status from `GET /api/publishing` and the UI/logs; report the bug. | Yes if logs are the only evidence |

## Review and publishing

| Code / status | Meaning | Next step | Stop? |
| --- | --- | --- | --- |
| `403 project_access_denied` on `/api/review/queue` or video | Reviewer is not a project member or role too low | Ask a project manager to add the reviewer with role `reviewer`. | No |
| `404 video_not_found` | Wrong/old video id | Use the current video from the content or queue; old versions may be superseded. | No |
| `409 approval_required` (publish) | The video has no approval or the approval was invalidated by a new version | Review the new version (recipe 6). | No |
| `409 no_video_to_publish` | Content has no current video | Render it (recipe 3) or check the content's videos. | No |
| `400 account_not_assigned_to_project` | Social account is not assigned to the project | Manager assigns it (`POST /api/projects/{id}/social-accounts`). | No |
| `201` with status `blocked` and "No publishing adapter configured" | Publishing is disabled in this build (mock/webhook only) | Treat as expected; do not retry. Ask a human if real publishing is required. | Yes if publishing is the goal |
| `403`/`404` on `/api/costs/content/{id}/history` or `/api/costs/video/{id}` from another project | No project check is missing, but access may still be governed elsewhere | Do not use cross-project ids; use the project costs endpoint. | No |
| `400 dependencies_present` (project delete) | Content/media still exist | Archive/delete content/media first or keep the project. | Yes if data loss is possible |
| `400 cannot_delete_self` | Admin cannot delete their own account | Ask another admin. | Yes |
| `409 email_exists` | User already exists | Use the existing account; do not create a duplicate login. | No |
| `400 invalid_role` | Role not in the allowed set | Use owner/admin/manager/editor/reviewer/viewer. | No |
| `400 confirmation_required` | Restore/publish/promote without `{"confirm": true}` | Send the confirmation explicitly. | No |

## Provider and configuration endpoints

| Code / status | Meaning | Next step | Stop? |
| --- | --- | --- | --- |
| `400 unsupported_provider` | Provider not in the allowed list | Use one of the supported providers; ask a human for a new integration. | Yes if a new provider is needed |
| `400 missing_api_key` | Provider connection/test without a key | Add the key through the admin/provider flow (never print it). | Yes if you lack the key |
| `409 email_exists` (provider/user) | Duplicate identifier | Use the existing record. | No |
| `502 provider_test_failed` | `/models` call failed for a valid-looking connection | Check base URL, network, and key; retry once after fixing. | Yes if repeated |
| `403 insufficient_role` | Admin-only action (audit/users/providers/status changes) | Ask a global admin/owner. | Yes for any settings change without human approval |
| `404 provider_not_found` / `invalid_id` | Unknown id or malformed UUID | Re-read the id from the list; do not guess. | No |
| `tool_not_found` (MCP) | Tool name is not one of the five | Use list_projects/list_content/get_content/get_render_job/queue_render. | No |
| JSON-RPC `-32601` | Unknown JSON-RPC method | Use `tools/list` or the documented method names. | No |
| `404` on `/api/mcp` for unknown tool | MCP route/tool mapping issue | Check the tool name; the route itself is `/api/mcp`. | No |

## 5xx, timeouts and duplicate prevention

- `500 internal_error` / `502` / `503` / connection reset: the server may have processed the
  request. **Before retrying a create/run, check for the side effect**: list render jobs for the
  content, get the content's videos/versions, get the execution by the id from a previous
  response, or re-read the workflow's executions. If a new resource exists, use it; if it does
  not, retry once with the same idempotency intent. `/api/render-jobs` returns the active job
  rather than duplicating, but workflow execute is not idempotent and can create another run.
  Known 500s in this build: `GET /api/costs/budgets?project_id=` and `/api/costs/alerts`
  (Gap 19), `GET /api/projects/{id}/members` (Gap 4), publishing job logs (Gap 6), and
  `POST /api/projects/{id}/workflow` with an existing template key (unique violation, Gap 21).
- Timeout on `POST /api/workflows/{wid}/execute`: the run may still be executing or already
  finished. Re-read `GET /api/workflow-executions/{eid}` if you have the id; otherwise read the
  workflow's executions and look for a run for that content/version. Do not issue a second
  execute until you know the first is not queued/running.
- Slow but successful: the API can take 20+ s when the renderer is unreachable (DNS/connection
  timeouts). Do not abort-and-retry blindly; read the error after the timeout window.
- Recursion/500 on publishing logs (Gap 6) and zero-stage retries (Gap 5) are known defects:
  treat them as "the operation did not do what it claimed" and verify state, not the 200.
- A job that stays `queued` with `worker_id: null` is not a 500: no render worker is running.
  Cancel it or render via workflow execute/`regenerate full`; polling will never finish it.

## Not errors, but surprises

These do not fail the request but will mislead you if you assume otherwise:

- `POST /api/publishing` returns `409 approval_required` unless the **current** video has a valid
  approval. A `201` with status `blocked` has a body of only `{id,status}`; the "no adapter"
  text is in the job's `error` from `GET /api/publishing`.
- `/api/review/queue` returns one row per **video version**, including superseded ones, all with
  `status: ready`. Filter to the newest video per content before approving.
- Cancel on a **failed** execution returns 200 and rewrites it; awaiting/succeeded return 400.
- `PATCH /api/content/{id}` with `assets` does not attach them (returns `updated: []`); attach at
  create or in a scene.
- Restore returns `201`, not 200, and `/versions/1/restore` 404s because content starts at v2;
  use the current version. `approvals_invalidated` is 0 when there was no approval.
- `changes_requested` adds a second approval and does not invalidate the prior approved one, so
  a video can show two active approvals.
- `POST /api/projects/{id}/workflow` with a template key that already exists 500s on a unique
  violation instead of returning 409; use explicit `stages` or a different key.
- `POST /api/social/accounts` with `capabilities` as a list returns 422; it must be an object.
- An unconfigured cost stage has `amount_usd: null` and is not in `unknown_stages`.

## New errors and behavior from the production-run/style-template work

Production runs:

- `self_approval_not_allowed` (403): the content author/requested-by cannot approve their
  own run/video. Use another reviewer.
- `version_conflict` (409): `confirm_version` does not match the current video version.
- `run_not_found` (404), `content_not_in_project` (400), `template_not_found` (404).
- `not_retryable` (400): only failed/blocked runs can be retried. `not_cancellable` (400):
  only queued/running/awaiting runs can be cancelled. `run_not_awaiting_approval` (409):
  the run is not waiting for a decision. `video_not_found` (409): no rendered video for
  approval. `invalid_decision` (400): decision must be approved/rejected/changes_requested.
- `invalid_signature` (401) on `/api/n8n/callbacks/{token}`; `callback_run_not_found` (404);
  `invalid_json` (400); `callback_error` (400) if the callback could not be applied.
  A duplicate `delivery_id` is not an error: it returns `{"duplicate": true}`.
- Retry/cancel create/cancel attempts without rewriting the old attempt's steps. The app
  marks the ledger authoritative and best-effort calls n8n; if the n8n cancel/resume webhook
  is unavailable, the ledger still changes and the response includes `n8n_resume` status.

Style templates:

- `source_required` (422): provide exactly one of `file` or `url`.
- `invalid_ocr_lang` (422): allowed en/zh/ja/ko.
- `invalid_timeout` (422): 30–3600 seconds; `invalid_workers` (422): 1–16.
- `file_too_large` (413): above `STYLE_ANALYSIS_MAX_BYTES` (default 1 GiB).
- `rea_video_missing` / `ffprobe_missing` / `unavailable` (503): clear unavailable state,
  not a silent empty template.
- `analysis_not_ready` (409): requested `/spec` before the analysis reached `succeeded`.
- `template_required` (422/400 depending on route): a style template id is required for
  analysis/spec paths that need one.

Fixes in this pass: `/api/review/queue` now returns only the latest video per content;
decisions invalidate prior approvals for the same video version (including
`changes_requested`); self-approval is blocked; `confirm_version` is compared as a string;
`retry-failed` creates stage rows for the new execution; production-run callbacks de-duplicate
by `delivery_id` and a render callback now creates a content/video version and invalidates
approvals. `/api/costs/alerts` and `/api/projects/{id}/members` were still returning 500 at
the time of this note; use the documented alternatives until fixed.

## When to stop and ask a human

Stop immediately and ask when any of these is true:

1. The action is in the safety list: approving content, publishing, deleting, changing users,
   providers, settings, budgets, or prices — without an explicit human approval.
2. You are the author/requester and the only available approver.
3. A create/run may have happened and you cannot determine whether it did; you are about to
   repeat it and it could duplicate work, cost money, or create two versions.
4. The estimate is unusable (unknown/null stages, no budget, unclear currency) or a budget is
   blocked/exceeded.
5. The error is a 5xx after a side effect, or the resource is in an inconsistent state (video
   exists but job failed; retry reports success with no stages; approval invalidated by a new
   version you did not intend).
6. You need to change data you do not own (another project/user/org) or the only path requires
   an admin action.

When asking, include: the endpoint, the exact request (redact secrets), the response status and
code, the ids, what you checked for side effects, and what you need decided. Do not include
passwords, API keys, session cookies, or full encryption payloads.
