# Deployment and Operations

## One-command install

```bash
git clone https://github.com/hungpt99-dev/ai-content-studio.git
cd ai-content-studio
./install.sh --profile quick --noninteractive
```

The installer detects Linux distribution/arch, verifies Docker Engine and Compose v2, checks RAM/disk/ports (defaults 2048 MiB / 10 GiB / 8080 and 5678), generates secrets into mode-0600 files, creates the data directories and Docker network, builds/starts the stack, applies the schema/seed, waits for health, and prints the summary/URLs. Existing installs are idempotent: rerun with `--noninteractive`; the installer requires the existing `.env`/`.install.env`, refuses URL/port/state changes, and never overwrites secrets.

Useful options: `--profile quick|production|external`, `--domain`, `--acme-email`, `--data-dir`, `--app-port`, `--n8n-port`, `--n8n-url`, `--renderer-url`, `--renderer-token-file`, `--database-url`, `--n8n-data-dir`, `--renders-dir`, `--postgres/--n8n/--renderer` modes, `--pull`, `--no-seed`, `--min-disk-gb`, `--min-ram-mb`, `--noninteractive`, `--interactive`, `--help`.

## Profiles

- **Quick** — bundled PostgreSQL, n8n, deterministic renderer, and the app; no reverse proxy. Best for a fresh VPS/scratch deployment.
- **Production** — the Quick stack plus Caddy on 80/443 (or custom `--caddy-http-port`/`--caddy-https-port`), HSTS/security headers, and HTTPS for `--domain`/`--acme-email`. Bundled dependencies remain optional; use external services where you already run them.
- **External** — the app only; `--postgres external --n8n external --renderer external` with `--database-url`, `--n8n-url`, `--renderer-url`, `--renderer-token-file`, and optional `--n8n-data-dir`/`--renders-dir`. No duplicate services. The installer creates/uses the app network; for external services on a shared Docker network, pass `AI_STUDIO_NETWORK=<existing>` and the external flow allows that network with a warning (or `--allow-existing` via the setup helper).

## Requirements

Ubuntu/Debian, x86_64 or arm64, Docker Engine + Compose v2, ~2 GiB RAM, ~10 GiB free disk, and free app/n8n ports. Outbound image pulls are required for the first run. The installer refuses unsupported systems, insufficient resources, or conflicting ports with recovery instructions.

## Environment

The installer generates `STUDIO_SECRET_KEY`, `STUDIO_ENCRYPTION_KEY`, admin/manager passwords, `POSTGRES_PASSWORD`, `N8N_ENCRYPTION_KEY`, and `RENDERER_TOKEN` into mode-0600 `.env`/secrets files; it does not print them. `.env`/`.install.env` are never overwritten. Existing deployments require the existing state; changing URLs/ports/data dirs on rerun is rejected. Data/media/renders/Postgres/n8n live under `--data-dir` (default `.data` or the existing path). `DATABASE_URL` must target the `n8n_content` database with `search_path=studio`; use the supported `?options=-csearch_path%3Dstudio` form (or the equivalent connection option) rather than an unsupported query parameter.

## Lifecycle

- `./start.sh` — start from install state, ensure images, start dependencies/app, wait for health, print URLs; recovery/restore instructions on failure.
- `./stop.sh` — stop containers; preserve data/volumes; print restart instructions.
- `./restart.sh` — stop/start (or use `start.sh` after `stop.sh`).
- `./update.sh` — optional pre-update backup (`--no-backup` to skip), retag the current image as `*--pre-update`, rebuild, apply the schema, restart dependencies/app, verify health, print the pre-update tag/rollback instructions; dies with recovery text if health fails.
- `./backup.sh --output DIR` — Postgres custom dump, consistent n8n SQLite snapshot, media/renders/Caddy config, and `.env`/`.install.env`/token/secrets in `config/`, plus a sha256 manifest. Refuses a non-empty output by default.
- `./restore.sh BACKUP_DIR` — safety backup by default, stop/restore Postgres/SQLite/media/renders/Caddy/config, restart/re-verify; preserves old data with timestamps. External Postgres/n8n/renderer are outside the bundled backup scope unless backed up separately.
- `./doctor.sh` — read-only report (preflight, images, containers/health, app/Postgres/n8n/renderer, dirs, backups); exits nonzero on failures.
- `./uninstall.sh` — stop/remove containers/network; preserve data/env/state by default; `--purge-data` requires confirmation/`--yes` (optional `--no-backup`).

## Production and external

Production Caddy uses `deploy/Caddyfile` (HTTPS, HSTS/security headers, reverse proxy to the app). ACME/HTTPS requires a real DNS-reachable domain; a local Caddy smoke test uses a local certificate. External installs must use reachable endpoints (same Docker network or published/host-reachable addresses); container IPs on a different network are not automatically routable. The external flow checks the app, external n8n, and external renderer (the renderer check uses the configured token), and the installer refuses unrelated in-use networks unless the external/shared-network flow explicitly allows them.

## Verification status (scratch host)

| Scenario | Result |
| --- | --- |
| Fresh Quick install, rerun/update, backup/restore, stop/start, uninstall preserving data | Verified; data intact; health OK |
| Existing idle Docker network reused | Verified |
| Port conflict / insufficient disk | Preflight detected and refused with recovery text; no stack deployed |
| Interrupted install (timeout) + rerun repair | Verified; install completed/healthy on rerun |
| External shared-network install | App/external n8n started healthy; external renderer health-check repair was still failing in the scratch test (token/health-check path); not fully verified |
| Production Caddy/HTTPS/ACME | Not verified (no real domain/DNS/ACME in this environment) |
| Reboot persistence | Not tested via an actual reboot; container stop/start verified |
| Bundled renderer image clean build | Verified in cached/light layers; clean-environment rebuild not separately reproduced |

## Known limitations

The bundled renderer is a deterministic placeholder, not generative video. There is no native scheduler, MCP server, webhooks, CLI, REST API v1, analytics ingestion, concurrent/remote workers, partial regeneration, or cost tracking. Publishing adapters are absent, so publishing jobs stay `blocked`. Production ACME/real-domain, reboot, and the external renderer health-check repair remain unverified in this environment. The audit/implementation backlog is documented separately when available.
