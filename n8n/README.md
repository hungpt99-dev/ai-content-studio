# Top 5 Review — n8n workflow package (full path + demo fast path)

This package runs a production path through n8n: an orchestrator plus one sub-workflow
per step (analyze, research, script, assets, storyboard, TTS, render, QC, approval, publish),
a callback signer, and an error workflow. The full path is the default. The built-in Top 5
demo is opt-in (`N8N_DEMO_FAST_PATH=true`) and is kept for rollback; the old app workflow and
`/opt/top5-render` renderer are also kept.

**Publishing is disabled.** The publish step is present for the full contract but does not
enable any social adapter. Nothing here is active on the live n8n; import is dry-run by
default and every workflow is imported inactive.

## Full-path behavior

- `script` reads the project's per-task AI config (`GET /api/projects/{id}/ai-config`) and calls
  the configured OpenAI-compatible chat endpoint with the n8n `AI Gateway` credential. It does
  not call a provider directly from Studio.
- `assets` builds placeholder asset records from the template shots. No AI image/video provider
  is configured; this is explicit, not a silent skip.
- `storyboard` maps script scenes onto template shots/settings.
- `tts` reports `no_tts_engine` when no voice/engine is configured; render uses a silent audio
  bed. A real TTS engine/voice must be added before voiceover production.
- `render` calls `/render-script` on the renderer, which draws the script/storyboard as
  1080x1920 text scenes and probes the result (QC). It does not reuse source footage, voice,
  logos or music.
- `qc` fails the run when the renderer reports `qc_pass=false` or the video is missing; the
  orchestrator calls `run.failed` with `step_key=qc` instead of continuing to approval.
- The orchestrator always keeps the callback context so terminal callbacks include the run's
  signed callback URL, even after sub-workflow outputs replace the input item.

## Files

| Path | Purpose |
| --- | --- |
| `manifest.json` | 13 workflows: name, version, file, sha256, body_sha256, `active: false`. |
| `workflows/*.json` | Exported workflow JSON, 13 files (10 step subworkflows, orchestrator, callback signer, error workflow). |
| `build_workflows.py` | Rebuilds the step JSONs and manifest from the source specs; emits `workflows/<file>` paths for import. |
| `import.py` | Idempotent import. Dry-run by default; `--apply` imports/updates only (never activates). |
| `mapping.json` | Placeholder/sub-workflow name mapping used by the import/orchestrator. |
| `../tests/n8n/test_import_idempotent.py` | Imports into a live n8n and asserts 13 workflows, no placeholders, second import `0 workflow(s)`. |
| `../tests/n8n/test_workflow_contract.py` | 13-workflow manifest/contract, required step names, non-empty nodes, orchestrator calls `step-render`, no placeholder leftovers. |
| `../tests/test_n8n_runs_unit.py` | HMAC signing, replay window, tamper rejection, empty-secret handling. |

## Run/callback contract

The app (`POST /api/production/runs`) calls the orchestrator webhook with a run token. The
orchestrator runs the step subworkflows; each step posts a signed callback to
`POST /api/n8n/callbacks/{token}` (HMAC-SHA256, timestamp + raw body, 300 s window) with a
unique `delivery_id`. The app de-duplicates by `delivery_id` and treats callbacks as data.
The app, not the workflow, authorizes approval/publishing.

Callback events: `run.started`, `step.started`, `step.completed`, `step.failed`,
`approval.requested`, `approval.resolved`, `publish.requested`, and `run.failed`. A
`step.completed` for `render` with a video path under `/opt/top5-render/renders/` creates a
content/video version and invalidates active approvals in the app.

## Import and activation

```bash
cd ai-studio
python3 n8n/import.py            # dry-run: validates, reports what would change
python3 n8n/import.py --apply    # imports/updates, keeps every workflow inactive
```

- Dry-run/apply is idempotent: the second run reports `0 workflow(s)`.
- The orchestrator and error workflow are imported last with resolved sub-workflow ids.
- Import does **not** activate workflows. Activation is a separate, explicit step after human
  review. The built-in demo is active nowhere.
- Back up `/var/lib/n8n/database.sqlite` and export workflows before any `--apply` against
  live n8n; the repo also ships an export at `../backups/ai-studio-phase/20261231T074636Z/n8n-workflows.json`
  (if present) or use `n8n export:workflow --all`.

## Verification performed

- `pytest tests/n8n -q` → **5 passed** (import idempotency against the test n8n, workflow
  contract, orchestrator wiring, callback HMAC/replay/tamper).
- `python3 n8n/import.py` dry-run → 13 workflows planned, no unresolved placeholders.
- `--apply` into the disposable n8n test instance → 13 imported inactive; second import → `0 workflow(s)`.
- `generic_render.py` was executed end-to-end with a 2-scene request: produced a 1080x1920
  6-second MP4, `qc_pass: true`, and `/render-script` returned the same result from the live
  renderer.
- Build/tests do **not** run the real n8n execution with an AI credential; they validate graph
  shape, import, and callback crypto. A full n8n execution with a real model/TTS voice and a
  social adapter remains untested/blocked.

## Known limits

- `assets` are template placeholders, not AI-generated images/video; no image/video provider is
  configured.
- TTS has no engine/voice in this build; renders use a silent audio bed. Add Piper/other TTS
  and a voice before voiceover production.
- Publishing has no social adapter and is intentionally disabled.
- The n8n orchestrator uses `executeWorkflow` for render; the render sub-workflow owns the
  HTTP call to the renderer. The contract test asserts that split.
