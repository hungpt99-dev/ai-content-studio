# AI Content Studio — n8n workflow package

This package runs the production path through n8n: an orchestrator, one sub-workflow per
step (analyze, research, script, assets, storyboard, TTS, render, QC, approval, publish),
a signed callback helper, and an error workflow. Imported workflows are inactive by
default; activation is always an explicit operator step.

## Runtime environment

The generated HTTP nodes read these n8n environment variables:

| n8n variable | Purpose |
| --- | --- |
| `STUDIO_WEBHOOK_SECRET` | `X-Studio-Token` for Studio internal pipeline endpoints and callbacks. |
| `STUDIO_CALLBACK_SECRET` | HMAC-SHA256 signing secret for callbacks to Studio. |
| `RENDERER_TOKEN` | Bearer token for the ffmpeg renderer (`RENDERER_TOKEN_FILE` on the renderer side). |

n8n blocks `N8N_`-prefixed variables from `$env` expressions, so use the aliases above.
Set `N8N_BLOCK_ENV_ACCESS_IN_NODE=false` (the default) or use n8n credentials.

Build the package with the URLs your deployment uses:

```bash
STUDIO_BASE_URL=http://ai-studio:8000 RENDERER_URL=http://renderer:8080 \
  python3 n8n/build_workflows.py
```

- `step-analyze` loads the latest spec/shots for `template_id` (if any) from
  `POST /api/pipeline/template`.
- `step-script` calls `POST /api/pipeline/script`, which uses the project's script provider
  connection or configured `LLM_BASE_URL` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_SESSION_ID`.
- `step-assets` creates generated text-card descriptors (never source footage or template
  placeholder assets).
- `step-storyboard` maps script scenes onto template shot settings.
- `step-tts` calls `POST /api/pipeline/tts`, using the configured TTS provider/voice
  (`espeak`, `piper`, `openai`, `elevenlabs`, or `none`).
- `step-render` calls `POST /render-script` on the ffmpeg renderer with the script,
  storyboard, audio path, and `require_audio:true`. The renderer burns captions in and
  produces a 1080x1920 MP4.
- `step-qc` fails the run when the render result has `qc_pass=false`; template placeholder
  assets and missing audio/assets fail QC in the renderer.
- The orchestrator posts a signed `step.completed` callback for `render` (registering the
  video version), then `approval.requested` and waits for approval.

## Import and activation

```bash
python3 n8n/import.py --base-url http://n8n:5678 --api-key "$N8N_API_KEY" --apply
```

- Default is dry-run; `--apply` creates/updates workflows and keeps them inactive.
- The second import is idempotent (`0 workflow(s)` when nothing changed).
- `--mapping PATH` overrides the local mapping file (used by tests).
- Import never activates workflows. Activate only after review/backup.

## Callback contract

`POST /api/n8n/callbacks/{token}` requires:
- `X-Studio-Token: <N8N_WEBHOOK_SECRET>`
- `X-N8N-Timestamp: <unix seconds>`
- `X-N8N-Signature: sha256=<HMAC-SHA256(STUDIO_CALLBACK_SECRET, timestamp + "." + raw_body)>`

The signer is implemented in pure JavaScript in the callback helper because n8n's Code
node sandbox disallows `require('crypto')`. Duplicate `delivery_id` deliveries are no-ops;
render callbacks are also idempotent by `render_hash` so a retried render never creates a
duplicate video version.
