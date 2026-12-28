# Contributing

Thanks for helping improve AI Content Studio.

## Ground rules

- Keep secrets out of commits. `.env` is ignored; do not commit tokens, passwords, rendered media, or private customer data.
- Report configured, built, and live-tested states separately. Do not claim end-to-end success from a build or typecheck alone.
- Update the README/architecture when API, deployment, or data-model behavior changes.
- Rebuild `frontend/dist` and commit it with UI changes; the container uses the prebuilt assets. Keep source and dist in sync.
- One logical change per pull request, with a clear description of the before/after behavior and any migration, storage, or integration impact.

## Development loop

1. Clone the repository and create a branch.
2. Compile the Python service: `python -m compileall app`.
3. Build the image: `docker compose build`.
4. Start the stack: `docker compose up -d`.
5. Smoke-test `/api/health` and the key project/content/workflow routes.
6. Open a pull request with the change, test notes, and any deployment impact.

There is no automated test suite committed in this export. Use the smoke checks above and report what you ran and what you observed.

## Source setup

The backend is Python 3.12 with `requirements.txt` and PostgreSQL (`n8n_content`, schema `studio`). The frontend source is in `frontend/src`; the image uses the prebuilt `frontend/dist`. This export does not include the original Vite `package.json`/lockfile, so rebuilding the frontend requires the original toolchain and assets.

The service expects a reachable renderer (`RENDERER_URL`, `RENDERER_TOKEN_FILE`, `RENDERS_DIR`) and n8n (`N8N_BASE_URL`, `N8N_SQLITE`). Startup creates tables when `AUTO_CREATE_TABLES=1`; there is no Alembic migration set. The seed is idempotent but demo-specific and expects `/opt/top5-render/renders`.

## Pull requests

- Keep secrets out of the diff; do not add `.env`, tokens, or media fixtures.
- Include a short test/verification note, including anything not tested.
- Do not change the public API contract without noting the affected clients or documenting the migration.
- For UI changes, update `frontend/dist` and confirm the container serves the new bundle.
- For data/schema changes, call out the backup and rollback path; prefer additive changes.