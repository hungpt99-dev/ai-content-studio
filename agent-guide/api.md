# AI Content Studio API reference

Base URL: `http://<host>:<port>/api` (the app also serves the SPA at `/`). JSON bodies and
JSON responses; timestamps are ISO-8601 with UTC offset; ids are UUID strings except where a
route takes an int (`/versions/{version}`).

Two error envelopes exist and callers must accept both:

- `HTTPException` failures: `{"detail": {"code": "...", "message": "..."}}` (sometimes the
  detail is a plain string, or a list for 422 validation).
- The catch-all handler: `{"code": "internal_error", "message": "Unexpected server error"}`
  with HTTP 500, and the real traceback is only in the server log.

`422` means a body/query/type error (FastAPI validation); `detail` is a list of
`{loc, msg, type}`. `401` is authentication, `403` is authentication but insufficient role,
`404` is a missing object, `409` is a state/conflict error, `400` is a bad request or a
refused state transition.

## 1. Authentication

| Endpoint | Role | Notes |
| --- | --- | --- |
| `POST /api/auth/login` | none | Body `{"email": "...", "password": "..."}`. Sets `studio_session` (HttpOnly, 12 h) and `studio_csrf` cookies, returns `{"user": {"id","email","display_name","global_role","is_active"}, "csrf": "..."}`. Bad credentials → `401 {"detail":{"code":"invalid_credentials"}}`. |
| `POST /api/auth/logout` | none (any cookie or none) | Clears both cookies, returns `{"ok": true}`. The JWT is not revoked server-side. |
| `GET /api/auth/me` | any valid session | Returns `{"user": {...}, "projects": [{"id","name","slug","status","project_role"}]}` for memberships only. Global owner/admin still see only projects they are members of in this list (they see all projects on `GET /api/projects`). |

Session cookie: `studio_session`. CSRF token: `studio_csrf` cookie / `csrf` field, sent as
header `x-csrf-token`. Send it on every non-GET request even though the server does not
currently enforce it (Gap 7). There are no API keys and no bearer tokens.

Login with the lowest global role that works (`viewer` for reads, `editor` for content/script
work, `manager` for workflows/publishing/members, `admin`/`owner` for user and provider
administration). Global roles: `owner` > `admin` > `manager` > `editor` > `reviewer` >
`viewer`; project roles use the same set.

## 2. Endpoint reference

Legend: **Role** is the minimum global or project role required. Where a route takes a
`project_id`, the caller must be a member of that project at that role (global
owner/admin bypass project checks).

### 2.1 Projects — `/api/projects`

| Method & path | Role | Purpose / inputs |
| --- | --- | --- |
| `GET /api/projects` | any | Lists projects visible to the caller: all active projects for global owner/admin, otherwise memberships. Response `{"items": [{"id","name","slug","status","category","language","timezone","accent_color","logo_url","role","counts":{...}}], "role": "global_admin"\|"member"}`. `counts` has `total_content`, `statuses`, `pending_approval`, `published`, `failed_executions`, `running_executions`. |
| `POST /api/projects` | global manager+ | Body: `name` (2–160), optional `slug`, `description`, `category`, `language` (default `vi`), `target_audience`, `timezone` (default `Asia/Ho_Chi_Minh`), `platforms`, `topics`, `content_pillars`, `tone_of_voice`, `content_formats`, `competitor_refs`, `content_restrictions`, `accent_color`, `secondary_color`, `font_family`, `aspect_ratios`, `default_template_id`, `default_render_engine`, `default_resolution`, `default_voice_id`, `workflow_template_key` (default `top5-review`), `schedule_cron`, `approval_rules`, `membership_email`. Returns `201 {"id","name","slug"}` only — no counts, no settings. |
| `GET /api/projects/{project_id}` | project viewer | Returns `project`, `role`, `settings`, `members`, `workflows`, `counts`. |
| `PATCH /api/projects/{project_id}` | project manager | Partial update of project fields and settings fields. Returns `{"ok": true, "updated": [field names]}`. |
| `POST /api/projects/{project_id}/duplicate` | project manager | Creates a copy (settings and prompts copied, social credentials not). Returns `{"id","name","slug"}`. |
| `POST /api/projects/{project_id}/archive` | project manager | Body optional `{"reason": "..."}`. Returns `{"ok": true, "status": "archived"}`. |
| `POST /api/projects/{project_id}/delete` | project owner | Body must include `confirm` equal to the project name. `409 dependencies_present` if content or media exist. Returns `{"ok": true}`. |
| `GET /api/projects/{project_id}/overview` | project viewer | Analytics/overview payload (see `app/routers/analytics.py`); shape varies with data. |
| `GET /api/projects/{project_id}/members` | project viewer | Returns `{"items": [{"user_id","email","display_name","global_role","project_role"}]}`. |
| `POST /api/projects/{project_id}/members` | project manager | Body `{"email": "...", "project_role": "editor"}` (role must be one of the six). Adds or updates membership. Returns `201 {"ok": true}`. The caller must already be project manager/owner of that project (or a global admin/owner); a global manager who is not a member gets `403 project_access_denied`. |
| `PATCH /api/projects/{project_id}/members/{user_id}` | project manager | Same body; updates that member's role. `404 member_not_found`. |
| `DELETE /api/projects/{project_id}/members/{user_id}` | project manager | Removes a member. `400 cannot_remove_owner` when removing the project owner and the caller is not global owner/admin. |
| `GET /api/projects/{project_id}/ai-config` | project viewer | `{"items": [{"id","task","model","parameters","is_default","fallback_model","connection": {"id","provider"} | null}], "tasks": [...]}`. |
| `PUT /api/projects/{project_id}/ai-config/{task}` | project manager | `task` one of `research|script|storyboard|image|voice|qc|metadata`. Body `{"provider_connection_id","model","parameters","is_default","fallback_model"}`. Returns `{"ok": true, "id"}`. |

Example — create a project (works only with the Gap 1 fix applied):

```http
POST /api/projects
Content-Type: application/json
X-CSRF-Token: <csrf>

{"name": "Launch Notes", "language": "en", "workflow_template_key": "top5-review"}
```

```json
201 {"id": "6f8f5611-306c-49ae-a664-ebe14de988a6", "name": "Launch Notes", "slug": "launch-notes"}
```

### 2.2 Content — `/api/content`

| Method & path | Role | Purpose / inputs |
| --- | --- | --- |
| `GET /api/content` | any (scoped to memberships; global owner/admin all) | Query: `project_id`, `status`, `q`, `format`, `platform`, `page` (default 1), `page_size` (default 20, max 100). Returns `{"items": [summary], "page","page_size","total"}`. Summary: `id, project_id, title, topic, angle, format, target_platform, status, current_version, published_url, scheduled_at, created_at, last_render_hash, last_video_version, pending_approvals, costs{...}`. Note `total` is computed over the whole scope, not the filtered set (Gap 12). |
| `POST /api/content` | project viewer (membership only; no minimum beyond viewer) | Body: `project_id`, `title` (2–240), optional `description`, `topic`, `angle`, `format` (default `short_video`), `target_platform` (default `tiktok`), `hook`, `verdict`, `cta`, `scenes` (list of dicts), `research`, `assets`. Creates the item plus its first content version. Returns `201 {"id","current_version","status"}`. **Current version starts at 2, not 1** (Gap 11). |
| `GET /api/content/{content_id}` | project viewer | Returns `content`, `current_version` (with `script_rows`), `versions`, `videos`, `approvals`, `executions`, `costs`, `video_costs`. |
| `PATCH /api/content/{content_id}` | project editor | Body: `title`, `description`, `topic`, `angle`, `format`, `target_platform`, `status` (`ARCHIVED` accepted), `scheduled_at` (ISO string). Returns `{"ok": true, "updated": [...]}`. |
| `POST /api/content/{content_id}/duplicate` | project editor | Creates a copy in the same project. Returns `201 {"id","current_version"}`. |
| `POST /api/content/{content_id}/archive` | project editor | Body optional `{"reason"}`. Returns `{"ok": true, "status": "ARCHIVED"}`. |
| `DELETE /api/content/{content_id}` | project manager | `409 publishing_history_present` if publishing jobs exist. Returns `{"ok": true}`. |
| `GET /api/content/{content_id}/versions` | project viewer | `{"items": [{"id","version","status","render_status","qc_status","render_hash","created_at","changed_fields"}]}` (newest first). |
| `POST /api/content/{content_id}/versions/{version}/restore` | project editor | Body `{"confirm": true}` required (`400 confirmation_required`). Copies the version's script/storyboard/research/assets into a new version, invalidates approvals, sets status `SCRIPT_EDITED`. Returns `{"id","current_version","approvals_invalidated"}`. |
| `PATCH /api/content/{content_id}/script` | project editor | Body: `hook`, `verdict`, `cta`, `scenes` (any subset), and `confirm_replace_approved` (default false). If the content has an active approval and you do not confirm, returns `409 approved_content_requires_confirmation`. Otherwise creates a new version, invalidates approvals, sets `SCRIPT_EDITED`. Returns `{"id","current_version","approvals_invalidated"}`. |
| `POST /api/content/{content_id}/regenerate` | project editor | Body `{"scope": "full\|video\|hook\|scene\|verdict\|cta\|narration", "scene_id": "...", "instruction": "..."}`. |
| | | `full`/`video`: calls the renderer synchronously, creates a new content version + video version, invalidates approvals, sets `READY_FOR_REVIEW`. Returns `{"id","current_version","video_id","approvals_invalidated","render_hash"}`. Renderer failure → `502 render_failed`. |
| | | `hook`/`scene`/`verdict`/`cta`/`narration`: requires a project `script-writing` prompt and an AI config for task `script` with a provider key. Without them → `409 ai_provider_unavailable`. Provider failure → `409 ai_generation_failed` / `502 unexpected_ai_output`. For `scene`, sets that scene's narration; for `hook`/`verdict`/`cta`, replaces that field; otherwise sets `hook`. Returns `{"id","current_version","approvals_invalidated"}`. |
| `POST /api/content/ideas` | project viewer (membership) | Body `{"project_id","count": 5, "topic": ...}`. Returns `{"ideas": [...], "model": "..."}`; `409 ai_provider_unavailable` without prompt/provider, `502 unexpected_ai_output` on a non-list payload. |

Example — create content then write a script:

```http
POST /api/content
{"project_id": "6f8f5611-306c-49ae-a664-ebe14de988a6",
 "title": "Launch Notes: three habits", "topic": "developer productivity",
 "angle": "listicle", "format": "short_video", "target_platform": "tiktok"}
```

```json
201 {"id": "95f132c8-d533-4cda-b412-285fc431fd18", "current_version": 2, "status": "IDEA_CREATED"}
```

```http
PATCH /api/content/95f132c8-d533-4cda-b412-285fc431fd18/script
{"hook": "Three habits that save an evening every month",
 "verdict": "Small habits, large payoff.",
 "cta": "Try one this week.",
 "scenes": [{"id": "s1", "start": 0, "dur": 6, "narration": "Hook here.",
             "subtitle": "Three habits", "visual": "hook"}]}
```

```json
200 {"id": "95f132c8-...", "current_version": 3, "approvals_invalidated": 0}
```

### 2.3 Workflows and executions

Routes live under `/api` but the workflows router declares no prefix; the paths below are exact.

| Method & path | Role | Purpose / inputs |
| --- | --- | --- |
| `GET /api/workflow-templates` | any | `{"items": [{"id","key","name","description","stages","is_preset"}]}` |
| `GET /api/projects/{project_id}/workflow` | project viewer | `{"workflow": {...} \| null, "versions": [...], "recent_executions": [...]}`. If the project has no workflow, `workflow` is null and `templates` is included. |
| `POST /api/projects/{project_id}/workflow` | project manager | Body: `template_key` or explicit `stages` (`key,name,type,enabled,order_index,prompt_id,model,timeout_s,retry,approval_required,template,platform,social_account_id,depends_on,condition,input_mapping,output_mapping`), `trigger_type` (default `manual`), `schedule_cron`, `changelog`. Returns `201 {"id","name"}`. Saves a draft version. |
| `GET /api/workflows/{workflow_id}` | project viewer | `{"workflow": {...}, "versions": [...], "executions": [...], "project": {...}}` |
| `PATCH /api/workflows/{workflow_id}` | project manager | Body: `stages`, `trigger_type`, `schedule_cron`, `changelog`. Creates a new **draft** version and returns `{"ok","version","status":"draft","current_version","validation":{"ok","errors","warnings"}}`. |
| `POST /api/workflows/{workflow_id}/rollback` | project manager | Body `{"version": N}`. Returns `{"ok","version","status":"active","current_version"}`. |
| `POST /api/workflows/{workflow_id}/activate` | project manager | Activates the workflow header only. Returns `{"ok": true, "status": "active"}`. **Not sufficient to run** — the current workflow version must also be `active` (Gap 2/3). |
| `POST /api/workflows/{workflow_id}/versions/{version}/validate` | project viewer | `{"ok","version","status","errors","warnings"}`. Structural rules: unique keys, valid `type` from `research|script|assets|storyboard|tts|render|qc|approval|publish|notify`, timeout 1–3600, retry 0–5, render stage needs a template, publish needs platform/account (warning), dependencies earlier, cron 5 fields when scheduled. |
| `POST /api/workflows/{workflow_id}/versions/{version}/approve` | project manager | `{"ok": true, "version", "status": "approved"}` (idempotent if already active/current). |
| `POST /api/workflows/{workflow_id}/versions/{version}/activate` | project manager | Requires status `approved` or `active`, else `409 version_not_approved`. Returns `{"ok","version","status":"active","current_version"}`. |
| `POST /api/workflows/{workflow_id}/archive` | project manager | `{"ok": true, "status": "archived"}` |
| `POST /api/workflows/{workflow_id}/execute` | project manager | Body `{"content_id": "...", "from_stage": "optional key"}`. Requires a content in the project and an `active` current version, else `409 workflow_not_active` / `400 content_id_required` / `400 content_not_in_project` / `400 stage_not_found`. Runs **synchronously** in the request and returns `202 {"execution_id","status","current_stage","paused"}`. Final statuses: `succeeded`, `failed`, `awaiting_approval` (paused). A thrown exception → `500 execution_failed`. The execution **GET** does not include a `paused` key — read it only from the execute/resume response. |
| `GET /api/workflow-executions/{execution_id}` | project viewer | `{"execution": {...status, current_stage, trigger_type, workflow_version, content_id, error, started_at, finished_at, duration_ms, stages:[{key,name,status,attempt,duration_ms,error}]}, "stages": [{key,name,status,attempt,started_at,finished_at,duration_ms,error,input,output}]}`. Skipped non-render stages have error `"not configured"`; a not-yet-reached publish stage can be `pending` before approval, then `skipped` after it. |
| `POST /api/workflow-executions/{execution_id}/retry-failed` | project manager | **Broken today** (Gap 5): creates a new execution and reports `succeeded` without running stages (zero stages). Returns `{"ok": true, "execution_id", "status"}`. `400 no_failed_stages` when nothing failed. |
| `POST /api/workflow-executions/{execution_id}/cancel` | project manager | **Failed executions: `200 {"ok":true,"status":"cancelled"}`** and it rewrites the execution (stage `cancelled`, attempt incremented, error cleared). **Awaiting/succeeded: `400 not_cancellable`.** Only queued/running would be cancellable in principle; execute is synchronous so that window is rare. |
| `POST /api/workflows/{workflow_id}/executions/{execution_id}/resume` | project manager | Requires status `awaiting_approval`/`paused`, a waiting stage, and a valid approval for the current video, else `409 approval_required` / `400 not_paused` / `400 no_waiting_stage`. Returns `{"execution_id","status","current_stage","paused"}`. |

Example — the four calls that make a workflow runnable and run it:

```http
POST /api/workflows/{wid}/versions/1/approve        -> 200 {"ok":true,"version":1,"status":"approved"}
POST /api/workflows/{wid}/versions/1/activate        -> 200 {"ok":true,"version":1,"status":"active","current_version":1}
POST /api/workflows/{wid}/execute                    {"content_id": "95f132c8-..."}
                                                     -> 202 {"execution_id":"8b019c9b-...","status":"awaiting_approval","current_stage":"approval","paused":true}
POST /api/workflow-executions/{eid}/resume           -> 200 {"execution_id":"8b019c9b-...","status":"succeeded","current_stage":"approval","paused":false}
```

### 2.4 Render jobs — `/api/render-jobs`

| Method & path | Role | Purpose / inputs |
| --- | --- | --- |
| `POST /api/render-jobs` | project editor | Body `{"content_id","content_version_id"?, "scope": "full\|video\|hook\|scene\|verdict\|cta\|narration" (default full), "operations"?, "max_attempts": 1–10 (default 3)}`. Creates a queued job, or returns the active job for that content. Returns `{"id","status","scope","content_version_id","queued_at","message"}`. |
| `GET /api/render-jobs?content_id=&limit=` | any (no project check) | List of job summaries (id, content_id, scope, status, qc_status, attempt, progress, error, timestamps). |
| `GET /api/render-jobs/{job_id}` | any (no project check) | Full job incl. `qc_report`, `videos[]`. |
| `POST /api/render-jobs/{job_id}/cancel` | any (no project check) | Cancels a queued job; flags a running job for the worker to stop. `409` with the queue error if already terminal. Returns `{"id","status","error"}`. |

A successful render creates a content version and a video version and invalidates approvals.
The current worker also attempts to record costs; see Gap 8 — it can mark the job `failed`
after the video exists, and no cost events are written.

### 2.5 Review — `/api/review/queue`, `/api/videos/{video_id}`

| Method & path | Role | Purpose / inputs |
| --- | --- | --- |
| `GET /api/review/queue` | project reviewer (or global owner/admin); optional `project_id`, `status` (default `ready`), `page`, `page_size` | `{"items": [video objects], "page","page_size","total"}`. `total` is a global count, not the filtered count (Gap 12). |
| `GET /api/videos/{video_id}` | project reviewer | Returns `video` (with `playback_url`, `download_url` signed token, `qc`, `active_approval`, `comment_count`), `content`, `project`, `current_content_version`, `versions`, `approvals`, `comments`, `assets`, `costs`, `content_costs`, `content_versions`. |
| `GET /api/videos/{video_id}/versions` | project reviewer | `{"items":[{id,version,status,render_hash,created_at,storage_path,is_current,...diff}], "current_version"}` |
| `POST /api/videos/{video_id}/comments` | project reviewer | Body: `timestamp_seconds?`, `category` (general\|visual\|audio\|subtitle\|script\|asset\|narration), `severity` (low\|normal\|high\|blocking), `body` (1–4000), `target_asset_id?`, `target_field?`. Returns `{"ok": true, "id"}`. |
| `POST /api/videos/{video_id}/decision` | project reviewer | Body `{"decision": "approved\|rejected\|changes_requested\|send_back_script\|send_back_storyboard", "notes"?, "confirm_version"?}`. `confirm_version` is typed `str` but compared to an int, so the guard is unusable: omit it (Gap 9). Sets content `APPROVED` or `REVISION_REQUIRED`. Returns `{"ok":true,"approval_id","content_status"}`. Any user can approve their own content (Gap 10). |
| `GET /api/videos/{video_id}/stream` | project reviewer | Streams the mp4 (`FileResponse`), no token needed. |
| `GET /api/videos/{video_id}/download?token=<signed>` | project reviewer | Requires the short-lived HMAC token from the video object; `403 invalid_or_expired_token` otherwise. |

### 2.6 Media and templates — `/api/media`, `/api/templates`

| Method & path | Role | Purpose / inputs |
| --- | --- | --- |
| `GET /api/media` | any member | Query: `project_id`, `kind`, `verification`, `q`, `shared_only`, `page`, `page_size` (default 24, max 100). Returns `{"items","total","page","page_size"}`; `total` ignores filters (Gap 12). |
| `POST /api/media/upload` | project editor (if `project_id` given) | `multipart/form-data`: `file` (required, max 200 MB → `413 file_too_large`), `project_id`, `kind` (one of `product_image|video|background|music|sfx|logo|font|other`), `license`, `source_url`, `creator`. Returns `201 {"asset": {...}, "duplicate_of": id|null}`. A file with a license is marked `verification_status: "verified"`; without one, `"unverified"`. Duplicates by sha256 are still stored as new assets with `duplicate_of` set (top-level on the response). |
| `GET /api/media/{asset_id}` | project viewer (or global admin for shared) | `{"asset": {...}, "licenses": [...]}`; the asset uses `verification_status`, not `verification`. |
| `POST /api/media/{asset_id}/license` | project manager | Body `license_type`, `license_url?`, `commercial_use`, `attribution_required`, `verified_by?`, `notes?`. Sets the license and `verification_status: "verified"`. Returns `{"ok": true}`. |
| `POST /api/media/{asset_id}/replace` | project editor | multipart `file`. Replaces bytes/hash/metadata, resets `verification_status` to `unverified` (license retained). Returns `200 {"asset": {...}}`, not 201. |
| `POST /api/media/{asset_id}/assign` | project manager | Body `{"project_id"}`. Moves an asset to another project. Returns `{"ok": true}`. |
| `POST /api/media/{asset_id}/archive` | project editor | Sets `archived_at`. Returns `{"ok": true}`. |
| `GET /api/templates` | any | Active templates visible to the project/org. `{"items":[{id,org_id,project_id,name,kind,description,version,supported_formats,input_schema,status,preview_url,created_at}]}` |
| `POST /api/templates` | global manager+ | JSON template object (`name`, `kind` from the template kinds, `project_id?`, `supported_formats`, `input_schema`, `status`, `preview_url`). Returns `201 {"id"}`. |
| `POST /api/templates/{template_id}/status` | global manager+ | Body `{"status": "active\|retired"}`. Returns `{"ok":true,"status"}`. |

### 2.7 Costs — `/api/costs`

| Method & path | Role | Purpose |
| --- | --- | --- |
| `GET /api/costs/content/{content_id}` | project viewer | Content totals, per-video breakdown, events, budget status. |
| `GET /api/costs/content/{content_id}/history` | **no project check** (Gap 13) | Same data wrapped as `{content_id, totals, breakdown, video_versions, events}`. |
| `GET /api/costs/video/{video_version_id}` | **no project check** (Gap 13) | Per-video totals, breakdown, content totals, events. `404 video_version_not_found` if missing. |
| `GET /api/costs/project/{project_id}?start=&end=` | project viewer | Project totals, by format/provider/stage/monthly, regeneration/failed-job cost, budgets, per-video costs. |
| `GET /api/costs/analytics?start=&end=&project_id=` | any (no membership check when `project_id` omitted) | Global/org cost analytics. |
| `GET /api/costs/pricing?provider=&service=` | any | Price registry rows. |
| `POST /api/costs/pricing` | global manager+ | Creates a price row (`provider`, `service`, `pricing_type` in input\|output\|tts\|search\|render\|storage\|other, `unit`, `unit_price`, `currency`, effective dates, source). |
| `PATCH /api/costs/pricing/{pricing_id}` | global manager+ | Closes the old window and inserts a new effective row. |
| `GET /api/costs/budgets?project_id=` | any | **500 `internal_error` today** (verified), so it is not usable for listing. Use `GET /api/costs/budgets/{project_id}/status` for budget rows/evaluation. |
| `POST /api/costs/budgets` | global manager+ | Body `name`, `scope` (organization\|project\|content\|production_job\|provider), `scope_id?`, `amount`, `currency`, `warning_thresholds`, `policy` (warn\|block), `project_id?` (required for project/content/production_job/provider scopes). |
| `PATCH /api/costs/budgets/{budget_id}` | global manager+ | Updates budget fields. |
| `GET /api/costs/budgets/{project_id}/status?additional_usd=&provider=&content_id=` | project viewer | Evaluates budgets against spend plus an estimate; returns budgets with utilization/level/blocked and alerts. |
| `GET /api/costs/alerts` | any | **500 / connection reset today** (verified), so there is no usable alerts list in this build. Check budget status directly. |
| `GET /api/costs/fx-rates`, `POST /api/costs/fx-rates` | any / global manager+ | FX rates. |
| `POST /api/costs/estimate` | project editor | Body is a Test Studio payload with `project_id` (required) plus optional `configuration`, `topic`, `format`, `target_platform`, `mode`, `execution_mode`, etc. Creates a **draft** test run and returns `{"run_id", "estimate": {run_id, by_stage[], total_usd, unknown_stages, budget_check, currency, basis}}`. It does not spend. An unconfigured stage (e.g. TTS) has `amount_usd: null`, `provider: "unconfigured"`, and is **not** added to `unknown_stages`; treat the total as a lower bound. |

Example estimate:

```http
POST /api/costs/estimate
{"project_id": "6f8f5611-306c-49ae-a664-ebe14de988a6"}
```

```json
200 {"run_id": "b834e1ef-...",
     "estimate": {"run_id": "b834e1ef-...",
       "by_stage": [
         {"stage": "research", "provider": "serper", "model_service": "search",
          "amount_usd": 0.015, "is_estimated": true, "usage_quantity": 5, "unit": "call"},
         {"stage": "script_generation", "provider": "none", "amount_usd": 0.0,
          "source": "configured_skipped"},
         {"stage": "media_discovery", "provider": "serper", "amount_usd": 0.003, ...},
         {"stage": "tts", "provider": "unconfigured", "amount_usd": null, ...}
       ],
       "total_usd": 0.03964261257648468,
       "unknown_stages": [],
       "budget_check": {"estimated_total_usd": 0.0396..., "within_budget": true,
                        "exceeds": false, "caps": {"ai": 0, "tts": 0, "media": 0.003,
                        "render": 0.021, "storage": 0.000642...}},
       "currency": "USD", "basis": "..."}}}
```

Note: actuals are not written by workflow renders or (currently) by render-job workers in this
build, so `GET /api/costs/content/{id}` shows zeros/`NO_DATA` after a successful render (Gap 8).
The estimate endpoint is the reliable cost number.

### 2.8 Social accounts and publishing — `/api/social`, `/api/publishing`

| Method & path | Role | Purpose |
| --- | --- | --- |
| `GET /api/social/accounts` | any | Org accounts (never returns tokens; includes `has_credentials`). |
| `POST /api/social/accounts` | any | Body `platform` (one of tiktok\|youtube\|facebook\|instagram\|other), `account_label`, optional `platform_account_id`, `handle`, `avatar_url`, `capabilities` (must be an object, not a list — a list gives `422`), `credentials` (access_token/refresh_token, encrypted at rest). Returns `201 {"id"}`. |
| `POST /api/social/accounts/{account_id}/disconnect` | any | Revokes and clears tokens. `{"ok":true}`. |
| `GET /api/projects/{project_id}/social-accounts` | project viewer | Assign accounts for a project. |
| `POST /api/projects/{project_id}/social-accounts` | project manager | Body `{"account_id","is_default"?, "publish_scope": "manual\|scheduled\|auto"}`. |
| `DELETE /api/projects/{project_id}/social-accounts/{account_id}` | project manager | Unassigns. |
| `GET /api/publishing?project_id=&content_id=` | any (scoped to memberships) | Jobs (id, project/content/video, platform, status, attempt, scheduled/published, external_url, error). The blocked reason is in each job's `error`. |
| `POST /api/publishing` | project manager | Body `{"content_id","social_account_id","scheduled_at"?}`. Requires the account assigned to the project, a current video, and a valid approval for that **current** video. Without a valid current-video approval → `409 approval_required`; no video → `409 no_video_to_publish`; unassigned account → `400 account_not_assigned_to_project`. On success returns `201 {"id","status"}`; with no adapter the body is only `{"id","status":"blocked"}` — the adapter text is in the job's `error` from `GET /api/publishing`, not in the create response. |
| `POST /api/publishing/{job_id}/retry` | project manager | Rechecks approval and adapter; increments attempt; returns `{"ok":true,"status"}` (`blocked` if no adapter, `409 approval_required` if no approval). |
| `GET /api/publishing/{job_id}/logs` | project viewer | **Broken today** (Gap 6): returns 500 / connection reset. |

### 2.9 Administration — `/api/system`, `/api/providers`

| Method & path | Role | Purpose |
| --- | --- | --- |
| `GET /api/system/audit?project_id=&action=&limit=` | global admin | Audit log entries (actor display name, details, ip). |
| `GET /api/system/users` | global admin | Users in the org. |
| `POST /api/system/users` | global admin | Body `email`, `password` (min 10), `display_name`, `global_role`. `409 email_exists`, `400 invalid_role`. Returns `201 {"id"}`. |
| `PATCH /api/system/users/{user_id}` | global admin | `global_role`, `is_active`. |
| `DELETE /api/system/users/{user_id}` | global admin | Deactivates a user; `400 cannot_delete_self`. |
| `GET /api/system/providers` | global admin | Provider connections (no secrets; `has_api_key`). |
| `POST /api/system/providers` | global admin | Creates a provider connection (`name`, `provider` openai\|anthropic\|openai_compatible\|local, `base_url`, `api_key`, `default_model`, `is_default`). |
| `POST /api/system/providers/{provider_id}/test` | global admin | Calls `{base_url}/models`; returns `{"ok":true,"models":n}` or `502 provider_test_failed` / `502 provider_unreachable` / `400 missing_api_key`. |
| `GET /api/system/status` | any | Integration health: database, renderer configured/path, n8n reachable/recent, model provider count, storage sizes. Never returns secrets. |
| `GET /api/system/analytics?project_id=&platform=&fmt=&start=&end=` | any, **no scoping** (Gap 14) | Imported analytics snapshots; `total` is the filtered row count. |
| `/api/providers` (separate router) | any for GET, any for POST/test/revoke | `GET /api/providers` lists org connections; `POST /api/providers` creates one (no role check); `POST /api/providers/{id}/test` and `/revoke` operate on org connections without a role check. These duplicate `/api/system/providers` with weaker checks. |

### 2.10 Versioned, MCP, webhooks, test studio (support surfaces)

- `GET /api/v1/projects`, `GET /api/v1/projects/{project_id}/content`, `GET /api/v1/content/{content_id}`,
  `GET /api/v1/render-jobs/{job_id}`, `POST /api/v1/content/{content_id}/render`,
  `GET /api/v1/publishing/{job_id}` — same session, project-checked for content/render/publish.
  `POST /api/v1/content/{id}/render` body `{"scope","content_version_id"?,"operations"?,"max_attempts"?}`
  returns `{"id","status","scope"}`.
- MCP: `POST /api/mcp` with JSON-RPC 2.0 `{"jsonrpc":"2.0","id":1,"method":"tools/list"}` or
  `tools/call` with `params={"name":"list_projects\|list_content\|get_content\|get_render_job\|queue_render","arguments":{...}}`.
  Tools: `list_projects`, `list_content` (project_id, limit), `get_content` (content_id),
  `get_render_job` (job_id), `queue_render` (content_id, scope?, operations?, max_attempts?).
  **No membership or ownership checks** (Gap 15); any authenticated session can queue a render for
  any content and read any content/job.
- Webhooks: `GET/POST /api/webhooks` (url, events from render.completed\|render.failed\|publish.published\|publish.failed\|approval.approved\|approval.rejected\|content.scheduled) and `POST /api/webhooks/{endpoint_id}/test` with `{"endpoint_id"}`. No role check on create; delivery is asynchronous by design.
- Test Studio: `GET /api/test-studio/catalog`, `GET /api/test-studio/projects/{project_id}/defaults`,
  `POST /api/test-studio/runs` (create a draft/full run), `GET /api/test-studio/runs?project_id=&status=`,
  `GET/DELETE /api/test-studio/runs/{run_id}`, `POST /api/test-studio/runs/{run_id}/estimate`,
  `/execute` (body `{"full": bool, "confirmed_over_budget": bool}`), `/cancel`, `/promote`
  (manager, `{"confirm": true}`). These create real work and costs; use `/api/costs/estimate`
  when you only need a number.

## 3. Status values you will see

- **Content item**: `IDEA_CREATED`, `SCRIPT_EDITED`, `READY_FOR_REVIEW`, `APPROVED`,
  `REVISION_REQUIRED`, `ARCHIVED`. `PATCH` accepts any string and stores it; only these are
  produced by the API.
- **Content version**: `DRAFT`, `READY_FOR_REVIEW`; `render_status` `not_rendered|rendering|rendered|failed`;
  `qc_status` `not_run|passed|failed`.
- **Workflow**: `draft|active|archived`. **Workflow version**: `draft|approved|active`
  (read/written as `status`, but the column did not exist as shipped — Gap 1).
- **Execution**: `queued|running|succeeded|failed|cancelled|paused|awaiting_approval`.
  Stages: `pending|running|succeeded|failed|skipped|waiting|blocked|cancelled`.
  After a failed render, later stages can remain `pending` (observed), so a failed execution
  is the signal to stop, not a `pending` stage.
- **Render job**: `queued|running|succeeded|failed|cancelled`; `qc_status` `not_run|passed|failed`.
- **Video version**: `ready|processing|failed|superseded`.
- **Publishing job**: `blocked|queued|publishing|published|failed|skipped` (worker also uses
  `retrying` internally).
- **Cost**: event `status` `actual|estimated|pending|failed|refunded`; summary `cost_status`
  values include `NO_DATA` when there are no events.
- **Test run**: `draft|validating|estimated|ready|running|succeeded|failed|cancelled`.

## 4. Gaps that block an agent, and proposed fixes

None of these were applied to your repository; they are proposals for your approval.

| # | Severity | Symptom (verified) | Cause | Proposed fix |
| --- | --- | --- | --- | --- |
| 1 | **Blocks core** | `POST /api/projects` → `400 workflow_template_unavailable` with message `'status' is an invalid keyword argument for WorkflowVersion`; `POST /api/projects/{id}/duplicate` → 500; `GET /api/projects/{id}/workflow` → 500 (`'WorkflowVersion' object has no attribute 'status'`); workflow execute → 500 | Code passes/reads `status` on `WorkflowVersion`, but the model has no `status` column | Add `status = Column(String(32), default="active")` to `WorkflowVersion` in `app/models.py` (the app's startup schema check adds the column; restart). Optionally drop the stray `status=` kwargs in `ensure_workflow_for_project`/`clone_workflow`. One-line model change; then re-run project create + workflow execute. |
| 2 | High | `POST /api/workflows/{wid}/activate` returns active, but execute still `409 workflow_not_active` | Execute checks the *version* status; activate only sets the workflow header | Document the required approve+activate-version sequence (as this guide does), or make `activate` also activate the current version. |
| 3 | Medium | After `PATCH /api/projects/{id}/workflow` and before approval, the workflow's version status is `draft`; `GET /api/workflows/{id}` shows it correctly, but the UI/API naming is confusing | Version status is separate from workflow status | Add an explicit `active_version_id`/state on the workflow or return `can_execute` in `GET /api/workflows/{id}`. |
| 4 | Medium | `GET /api/projects/{id}/members` → 500 `'ProjectMember' object has no attribute 'user'` | Endpoint selects `ProjectMember, User` but reads `m.user` | Use the joined `User` object (the query already returns it) instead of `m.user`. |
| 5 | **Blocks retry** | `POST /api/workflow-executions/{id}/retry-failed` returns `succeeded` with a new execution that has **zero stages** and does not rerun anything | `retry_failed` creates a new execution but never inserts `WorkflowStageExecution` rows; `_run_stages` skips stages with no row | Create the stage rows for the new execution (same loop as `execute_workflow`) before `_run_stages`, and pass the failed start index if you want partial retry. Until then, re-run the workflow with `POST .../execute` instead. |
| 6 | Medium | `GET /api/publishing/{job_id}/logs` → 500 / connection reset (recursion in JSON encoding) | Reads `PublishingLog.metadata`; the model field is `event_metadata` (`metadata` collides with SQLAlchemy `MetaData`) | Return `l.event_metadata` (rename the model attribute if you prefer). |
| 7 | High (security) | CSRF is not enforced: a request with the session cookie but no `x-csrf-token` succeeds (`POST /api/content` → 201). `require_csrf` is defined and never used | Dependency not wired into routes | Add `Depends(require_csrf)` to state-changing routes (or a global dependency for non-safe methods), then keep returning `csrf` in login. Also set `secure=True` when served over HTTPS. |
| 8 | High (correctness/cost) | A render job can be `failed` with a valid video present; cost events are never written, so costs show `NO_DATA`/0 after renders. Workflow renders also write no cost events | `_record_render_costs` reads `content.org_id`, which `ContentItem` does not have; workflow render path does not call cost recording | Use the project's org (`Project.org_id` via `content.project_id`) and catch/log the error without failing the job after the video is committed; add cost recording to the workflow render path. Decide whether a post-video cost failure should leave the job `succeeded` with a warning. |
| 9 | Medium | `POST /api/videos/{id}/decision` with `confirm_version` as a string returns `409 version_conflict`; as a number returns `422` — the guard cannot succeed | Model field is `str`, compared with `int` video.version | Type it `int \| None` (or compare `str(body.confirm_version) == str(video.version)`), and keep the guard. |
| 10 | High (security/product) | Any reviewer can approve their own content; repeated decisions create multiple approval records; a new render invalidates approvals, but there is no check that the reviewer is not the requester/author | `decide` sets both `requested_by` and `decided_by` to the caller; no uniqueness | Reject when `requested_by == decided_by` unless a human override is explicitly granted; add a partial unique index for one active approval per video version. |
| 11 | Low | Content created via API starts at `current_version: 2` and has only version 2 (no version 1) | `ContentItem.current_version` defaults to 1, then `_make_version` adds 1 | Initialize new content to 0 or make `_make_version` use 1 when no versions exist. |
| 12 | Low | List `total` counts ignore filters (`/api/content`, `/api/media`, `/api/review/queue`) | `total` queries the unfiltered/scope set | Apply the same filters to the count query. |
| 13 | High (security) | Cross-project reads: `GET /api/costs/content/{id}/history`, `GET /api/costs/video/{id}`, `GET /api/render-jobs`, `GET /api/render-jobs/{job_id}`, `POST /api/render-jobs/{job_id}/cancel`, and all MCP tools (`list_content`, `get_content`, `get_render_job`, `queue_render`) have no project membership check | Handlers look up by id without `require_project_role` | Add the same project dependency used by content/render endpoints, and return 404 (not 403) for foreign ids if you prefer not to leak existence. |
| 14 | Medium | `GET /api/system/analytics` has no org/project scoping; any authenticated user can read all snapshots | Query is global | Scope to `user.org_id` and to projects the caller can access (or require admin for global). |
| 15 | High (security) | MCP `queue_render` can enqueue a render for any content id without membership; `list_content`/`get_content` likewise | `_tool` does not call `require_project_role` | Reuse the project access check per tool; return `-32602`-style tool errors for denied access. |
| 16 | Low | `GET /api/system/audit` and user/provider administration are admin-only, but `/api/providers` (separate router) has no role checks on create/test/revoke | Separate router | Reuse `_require_admin` or the same checks as `/api/system/providers`. |
| 17 | Info | `POST /api/projects` returns only id/name/slug; `GET /api/projects/{id}` is the full read | Design | No change needed; document that the create response is intentionally minimal. |
| 18 | Medium | `POST /api/workflow-executions/{id}/cancel` on a **failed** execution returns `200 {"ok":true,"status":"cancelled"}` and rewrites it (stage `cancelled`, attempt incremented, error cleared), instead of refusing | The cancel handler treats failed as cancellable | Decide intended semantics; if cancelling failed runs is unwanted, return `400 not_cancellable`. Documented as 200 here. |
| 19 | Medium | `GET /api/costs/budgets?project_id=` and `GET /api/costs/alerts` return 500 / connection reset | Unhandled exception in the list handlers | Fix the list handlers; until then use `/api/costs/budgets/{project_id}/status` for budget rows. |
| 20 | Medium (deployment) | `POST /api/render-jobs` jobs can stay `queued` with `worker_id: null`/`heartbeat_at: null` when no render worker is running | The API only enqueues; a separate worker must claim jobs | Document that a render worker must be running (or use workflow execute/`regenerate full` for synchronous renders). Not a code defect. |
| 21 | Low | `POST /api/projects/{id}/workflow` with an existing template key returns 500 on a unique violation instead of 409 | Missing `IntegrityError` handling for `(project_id, key)` | Catch the unique violation and return `409 workflow_already_exists`. |
| 22 | Medium | `/api/review/queue` returns every video version (superseded included) with `status: ready` | Query does not filter to the current version per content | Filter to the latest video per content (or add a `current_only` flag) and warn reviewers not to approve old rows. |
| 23 | Medium | `changes_requested` adds a second approval without invalidating the prior approved one, leaving two active approvals for one video | No invalidation/uniqueness on decision | Invalidate other approvals for the video version when deciding, and add a partial unique index for one active approval. |

## 5. Verification record

Environment: Docker Compose stack built from this repo (PostgreSQL 16, bundled placeholder
renderer, API), publishing disabled (no platform adapter).

As shipped (unpatched image, port 18099):

- Verified working: login/`/me`; `POST /api/content` and `GET /api/content/{id}`;
  `PATCH /api/content/{id}/script` (creates version 3); `POST /api/content/{id}/regenerate`
  with a section scope → `409 ai_provider_unavailable` (no AI config in the seeded project);
  `POST /api/media/upload` (201, license → verified, duplicate detection);
  `GET /api/costs/content|project`, `POST /api/costs/estimate` (200, total 0.0396 USD,
  budget within limits); `POST /api/videos/{id}/decision` with `approved` (200, content
  `APPROVED`) when `confirm_version` is omitted; `POST /api/publishing` → `201 blocked`.
- Verified failing: `POST /api/projects` and `/duplicate` (Gap 1), `GET
  /api/projects/{id}/workflow` and `/members` (Gaps 1/4), workflow execute (Gap 1), publishing
  job logs (Gap 6).
- Not verified: real provider/TTS/publishing/n8n paths.

Patched image (same source plus Gap 1's `WorkflowVersion.status` column, port 18098):

- End-to-end verified: create project (201), create content (201, current_version 2), patch
  script (version 3), approve + activate workflow version (200), execute (202
  `awaiting_approval` after a 0.5 s render), reviewer comment + approve (200), resume
  (`succeeded`, publish `skipped` with "approval valid; no publishing adapter configured"),
  review queue/comments/stream/download (200), cost estimate (200, 0.0396 USD).
- Also verified: `retry-failed` on a genuinely failed execution returns a new execution that is
  `succeeded` with no stages and no re-render (Gap 5); cancel returns `200` for a failed
  execution (rewriting it) and `400 not_cancellable` for awaiting/succeeded; a request with a
  session cookie but no CSRF header succeeds (Gap 7); a global viewer with no membership gets
  `403 project_access_denied` on content create and execute; no cookie gives `401
  unauthenticated`.

A fresh-agent pass (patched instance, guide-only documentation) ran all seven recipes: 80 checks
passed, 39 failed/unclear, several of them its own harness bugs. It confirmed the happy path and
produced the corrections folded into this file: `role` null for admins, `/members` 500 and a
non-member global manager 403, restore 201/current version, `GET /api/workflows/{id}` versions
without `status`, skipped error `not configured`, no `paused` in the execution GET, cancel 200 on
failed, render jobs stuck queued without a worker, the review queue including superseded versions,
publishing 409 prerequisite and minimal blocked body, budgets/alerts 500, `PATCH` content ignoring
`assets`, `verification_status`, social `capabilities` object, null TTS amounts not in
`unknown_stages`, `changes_requested` leaving two active approvals, and template-key workflow
creation 500 on a unique violation.
- A forced renderer outage produced an execution `failed` at stage `render` with error
  `renderer_unreachable`, later stages `pending`, and the HTTP 202 body
  `{"status":"failed","current_stage":"render","paused":false}`.

Not verified (needs credentials/services not present): AI/TTS provider success paths, real
publishing adapters, webhook delivery, n8n execution metadata, Test Studio full render with
costs, MCP authorization behavior.

## 6. Style templates and n8n production runs (Phase 1/3 additions)

### 6.1 Style-template analysis (analysis-only)

Auth: any logged-in user; project-scoped resources require project viewer.

| Method & path | Purpose / inputs | Response / errors |
| --- | --- | --- |
| `POST /api/style-templates/analyses` | Multipart `file` **or** form `url` (exactly one), optional `name`, `project_id`, `create_template` (default true), `vlm` (default false), `ocr_lang` (en/zh/ja/ko), `stems`, `asr`, `timeout_seconds` (30–3600), `workers` (1–16). Uploads are capped by `STYLE_ANALYSIS_MAX_BYTES` (default 1 GiB) and duration by 600 s; URLs are allowlisted and probed. Runs `rea-video decompose` only; never plan/remake/generate. | `202 {"id","status":"queued","status_url"}`. `422 source_required`, `invalid_ocr_lang`, `invalid_timeout`, `invalid_workers`, `file_too_large`; `503 rea_video_missing`/`ffprobe_missing`/`unavailable`; `400` invalid source. |
| `GET /api/style-templates/analyses?project_id=&status=&limit=` | List analyses (newest first). `{"items":[...],"count"}`. | |
| `GET /api/style-templates/analyses/{analysis_id}` | Status/summary/source/template ids. | `404 analysis_not_found`; `409` not needed for status. |
| `GET /api/style-templates/analyses/{analysis_id}/spec` | Normalized spec when `succeeded`. | `409 analysis_not_ready` with `{status,error_code}` otherwise. |
| `GET /api/style-templates?project_id=&status=&q=&limit=` | List style templates (name, current_version, status, project_id, version_id). | |
| `GET /api/style-templates/{template_id}` | Template + current version + spec + `shot_count` + `unknown_count`. | `404 template_not_found`. |
| `GET /api/style-templates/{template_id}/versions` | Versions with full specs. | |
| `GET /api/style-templates/{template_id}/spec` | Current version spec. | `404 version_not_found` if no version. |
| `GET /api/style-templates/{template_id}/shots` | Per-shot settings/captions/prompts/required inputs/constraints/unknowns. | |
| `GET /api/style-templates/{template_id}/unknowns` | Explicit unknowns (open/resolved). | |

The analysis worker runs in a daemon thread, writes `style_analyses`, `style_templates`,
`style_template_versions`, `style_shots`, and `style_unknowns`, and marks
`unavailable` when rea-video/ffprobe are missing. `create_template=false` still persists
the analysis and spec but no template. The source is stored only for the analysis and is
not reused in output.

### 6.2 Production runs (n8n-triggered)

Auth: project editor+ to create; reviewer+ (not the author) to decide; manager+ to retry/cancel.
Global owner/admin bypass project checks. The callback endpoint is public but HMAC-signed.

| Method & path | Purpose / inputs | Response / errors |
| --- | --- | --- |
| `POST /api/production/runs` | Body `project_id`, `content_id`, optional `template_id` (style template id), `template_version`, `topic`, `assets`, optional `idempotency_key`. Creates the run ledger, seeds 10 steps, calls the n8n webhook. Requires `N8N_WEBHOOK_SECRET` and `N8N_CALLBACK_SECRET`; otherwise the run is `failed` with a config error. | `202 {"run": <run>, "callback_url": "..."}`. `400 content_not_in_project`, `404 project_not_found/template_not_found`, `403 project_access_denied`. |
| `GET /api/production/runs?project_id=&status=&limit=` | List summaries (workflow name/version, project name, cost/duration aliases). `{"items":[...],"total"}`. | `403`/404 for unauthorized project. |
| `GET /api/production/runs/{run_id}` | Full run: steps (`steps` and `stages` alias), callbacks, cost/duration, n8n execution/provenance. | `404 run_not_found`, `403 project_access_denied`. |
| `POST /api/production/runs/{run_id}/decision` | Body `decision` (`approved`/`rejected`/`changes_requested`) and optional `notes`. Records an `ApprovalRecord`, invalidates prior approvals for that video version, rejects self-approval, and best-effort calls the n8n resume webhook. | `200 {"ok","approval_id","n8n_resume","run"}`. `403 self_approval_not_allowed`/project access, `409 run_not_awaiting_approval`/`video_not_found`, `400 invalid_decision`. |
| `POST /api/production/runs/{run_id}/retry` | Manager; creates a new attempt (old attempt preserved) and calls n8n. | `200 {"run": <new run>}`. `400 not_retryable`, `403/404`. |
| `POST /api/production/runs/{run_id}/cancel` | Manager; best-effort n8n cancel plus ledger cancellation. | `200 {"run": <run>}`. `400 not_cancellable`, `403/404`. |
| `POST /api/n8n/callbacks/{token}` | Public signed callback. Headers `X-Studio-Token`, `X-N8N-Timestamp`, `X-N8N-Signature: sha256=<HMAC-SHA256(secret, timestamp + "." + raw_body)>`. Body includes `event`, `run_id`, `attempt`, `step_key`/`order_index`, `status`, optional `output`/`error`, `delivery_id`. | `200 {"ok","duplicate","message"}`; `401 invalid_signature`, `404 callback_run_not_found`, `400 invalid_json/callback_error`. Duplicate `delivery_id` returns `duplicate: true` without mutation. |

Run statuses: `queued`, `running`, `awaiting_approval`, `succeeded`, `failed`,
`blocked`, `cancelled`. Step statuses: `pending`, `running`, `succeeded`, `failed`,
`waiting`, `blocked`, `skipped`, `cancelled`. A render callback with an output under
`/opt/top5-render/renders/` creates a new content/video version and invalidates active
approvals. `publish.requested` is recorded as `blocked` because no social adapter is
enabled; publishing still requires a Studio decision and an adapter.

Example — create a run and send a signed step callback (values elided):

```http
POST /api/production/runs HTTP/1.1
Content-Type: application/json
X-CSRF-Token: <csrf>

{"project_id":"...","content_id":"...","template_id":"...","topic":"Top 5","assets":[]}
```

```json
{"run":{"id":"...","status":"running","steps":[...],"stages":[...]},
 "callback_url":"https://ai-studio.home.arpa/api/n8n/callbacks/..."}
```

```http
POST /api/n8n/callbacks/<token> HTTP/1.1
Content-Type: application/json
X-Studio-Token: <N8N_WEBHOOK_SECRET>
X-N8N-Timestamp: <unix>
X-N8N-Signature: sha256=<hex>

{"event":"step.completed","run_id":"...","attempt":1,"step_key":"render",
 "order_index":6,"status":"succeeded","delivery_id":"...",
 "output":{"video_path":"/opt/top5-render/renders/.../video.mp4","qc_pass":true}}
```
### 6.3 Operational notes (Phase 4)

- `POST /api/production/runs` now sends `project_id` in the n8n webhook payload so the
  `script` step can fetch `/api/projects/{project_id}/ai-config` without an extra lookup.
- The full path is default: script uses the project AI config plus the n8n `AI Gateway`
  credential; assets are explicit template placeholders; storyboard maps script scenes to
  template shots; TTS reports `no_tts_engine` and render uses a silent bed; render calls
  `/render-script`; QC fails the run via `run.failed` with `step_key=qc` instead of continuing.
- The orchestrator keeps a `Callback context` node so the terminal callback includes the run's
  signed callback URL after sub-workflow outputs replace the input item.
- `/api/costs/alerts` and `/api/projects/{id}/members` were fixed (`.all()` misuse and joined
  `User` iteration) and return 200 in the live deployment.
- Live n8n import/activation was not run: the 13-workflow package imports inactive and
  publishing remains disabled. A real full execution needs an AI credential, a TTS engine/voice,
  and (for publishing) a social adapter.
