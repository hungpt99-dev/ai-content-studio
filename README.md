# AI Content Studio 🎬 — A control plane for multi-project AI short-video production

<p align="center">
  <img src="docs/dashboard.png" alt="AI Content Studio dashboard" width="90%">
</p>

<p align="center">
  <a href="https://www.python.org"><img src="https://img.shields.io/badge/python-3.12-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.12"></a>
  <a href="https://fastapi.tiangolo.com"><img src="https://img.shields.io/badge/fastapi-0.169-05998B?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI 0.169"></a>
  <a href="https://react.dev"><img src="https://img.shields.io/badge/react-typescript-61DAFB?style=flat-square&logo=react&logoColor=black" alt="React + TypeScript"></a>
  <a href="https://www.postgresql.org"><img src="https://img.shields.io/badge/postgresql-4169E1?style=flat-square&logo=postgresql&logoColor=white" alt="PostgreSQL"></a>
  <a href="https://docs.docker.com/compose/"><img src="https://img.shields.io/badge/docker--compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose"></a>
</p>

AI Content Studio is a multi-project control plane for AI short-video production. It manages projects, scripts, storyboards, prompts, workflows, media, reviews, approvals, and publishing intent while delegating rendering and n8n execution to existing services.

**Control plane, not render engine.** The app stores orchestration state and calls the renderer/n8n services; it does not render video or publish to social platforms itself. Media uploads and generated assets live on the configured storage volumes; the database stores metadata, paths, and hashes.

**Status.** The control plane is implemented and smoke-tested (health, login, project/content pages, production queue, approval gate). The one-command installer, lifecycle scripts, bundled renderer placeholder, and Quick/External deployment paths are implemented and exercised on a scratch host (fresh install, rerun, update, backup/restore, stop/start, uninstall preserving data). Production HTTPS/Caddy, real publishing adapters, MCP, the native scheduler, analytics ingestion, API v1, partial regeneration, and remote worker scaling are not implemented or verified; see the status table and Known Limitations. The bundled renderer serves a deterministic placeholder video, not generative video.

**Telemetry.** No update checks or telemetry are built in; the app calls only the renderer, n8n, and provider endpoints you configure.

[Live app](https://ai-studio.home.arpa) · [GitHub](https://github.com/hungpt99-dev/ai-content-studio) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Install

## Install (one command)

Requirements: Ubuntu/Debian (x86_64 or arm64), Docker Engine + Compose v2, about 2 GB RAM and 10 GB free disk (defaults; override with `--min-ram-mb`/`--min-disk-gb`), free app/n8n ports (defaults 8080/5678; override with `--app-port`/`--n8n-port`), and outbound image pulls. The installer detects the OS/arch, checks Docker/Compose/RAM/disk/ports, generates secrets into mode-600 files, creates data directories and the Docker network, builds/starts the stack, applies the schema/seed, waits for health, and prints the summary/URLs.

Quick (bundled PostgreSQL, n8n, and deterministic renderer; no reverse proxy):

```bash
git clone https://github.com/hungpt99-dev/ai-content-studio.git
cd ai-content-studio
./install.sh --profile quick --noninteractive
```

Interactive:

```bash
./install.sh
```

Production (domain + HTTPS via Caddy; optional bundled dependencies):

```bash
./install.sh --profile production --domain example.com --acme-email you@example.com --noninteractive
```

External Services (use existing PostgreSQL/n8n/renderer; no duplicate services):

```bash
./install.sh --profile external --postgres external --n8n external --renderer external \
  --database-url 'postgresql+psycopg://user:pass@host:5432/db?options=-csearch_path%3Dstudio' \
  --n8n-url http://n8n:5678 --renderer-url http://renderer:8080 \
  --renderer-token-file /path/to/renderer/token --noninteractive
```

Existing install / idempotent rerun:

```bash
./install.sh --noninteractive
```

Reruns require the existing `.env`/`.install.env`; they verify the stack and exit cleanly when healthy. The installer refuses to silently change URLs/ports/state and never overwrites existing secrets. Secrets are generated with mode `0600` and are never printed. The installer writes its state to `.install.env`; data/media/renders/Postgres/n8n live under `--data-dir` (default `.data` or the existing path) and are preserved by stop/start/update/backup/restore/uninstall (uninstall preserves data unless `--purge-data` is confirmed).

Useful options: `--help`, `--data-dir`, `--app-port`, `--n8n-port`, `--renderer-url`, `--renderer-token-file`, `--database-url`, `--n8n-data-dir`, `--renders-dir`, `--min-disk-gb`, `--min-ram-mb`, `--no-seed`, `--pull`, `--noninteractive`, `--interactive`. See [deploy/scripts/](deploy/scripts/) for the preflight/secret/network/health helpers and [DEPLOYMENT.md](DEPLOYMENT.md) for the lifecycle reference.

For the author's existing homelab stack, the supported path remains `docker compose up -d` with the existing PostgreSQL/renderer/n8n services; the installer is the fresh-VPS path. See [CONTRIBUTING.md](CONTRIBUTING.md#source-setup) for the source setup.

## Quick start

After `./install.sh` completes, the summary prints the app/n8n/renderer URLs and the account handling. Verify:

```bash
curl -fsS http://127.0.0.1:8080/api/health   # or the printed app URL
```

Open the app, log in with the credentials you set, create/open a project, add content, choose a workflow version, and execute it. The seed is idempotent and creates the org/users/workflow templates/demo projects/content/renders; on a fresh schema it requires `STUDIO_ADMIN_PASSWORD`/`STUDIO_MANAGER_PASSWORD` (the installer generates these unless you set them). Re-running the seed with existing users does not change passwords. The health endpoint is not a full render/publish test; live publishing is not enabled until an adapter exists.

## Features

- **Multi-project production** — independent projects with strategy, prompts, workflows, media, social accounts, members, and roles; access is enforced by project membership and global roles.
- **Versioned scripts and storyboards** — create, edit, duplicate, archive, and restore versions; regeneration creates a new version, and approvals are bound to the current version.
- **Workflow orchestration** — logical workflow templates and ordered stages, execution history, stage status, retries, and cancellation. The shipped Top 5 template runs idea → research → script → assets → storyboard → TTS → render → QC → approval → publish.
- **Review and approval** — review queue, video player, comments, decisions, approval records, and approval invalidation when content changes.
- **Media and assets** — uploads, licenses, replacements, assignments, rendered video versions, QC reports, and review comments.
- **Prompt library** — prompts with versions, restore, duplicate, archive, test, and stage assignment.
- **Publishing and social** — social accounts, publishing jobs, retries, and job logs; jobs stay blocked without a valid approval or platform adapter.
- **Operations** — audit events, analytics snapshots, provider connections, system status, and server-side RBAC.
- **One-command installation/profiles** — Quick bundles PostgreSQL/n8n/renderer; Production adds Caddy/HTTPS; External uses existing services; secrets/0600; idempotent reruns; no manual network/DB setup; install state.
- **Lifecycle management** — start/stop/restart/update/backup/restore/doctor/uninstall; data preservation; pre-update backup; schema/health verification; non-destructive uninstall; restore safety backup.
- **Deterministic bundled renderer** — a small HTTP renderer serves a deterministic placeholder video for smoke tests; the live homelab renderer is the real integration; no ffmpeg runtime dependency.

### Full feature status

| Capability | Status |
| --- | --- |
| Multi-project/content/workflows/approvals/media/prompts | Implemented; smoke-tested |
| Publishing adapter (YouTube/TikTok) | Missing/blocked; jobs stay `blocked` |
| Bundled renderer | Placeholder/deterministic; not generative video |
| Quick install + lifecycle (start/stop/update/backup/restore/doctor/uninstall) | Implemented; verified on a scratch host |
| External services (existing Postgres/n8n/renderer) | Implemented; shared-network test; endpoint/token checks |
| Production HTTPS/Caddy | Implemented; not verified with a real domain/ACME (local Caddy smoke test pending) |
| Native scheduler | Missing; manual/n8n only |
| REST API v1 / MCP / webhooks / CLI | Missing; existing session-cookie `/api` only |
| Analytics ingestion/collection | Missing/partial; snapshots only |
| Concurrent workers/remote workers/partial regeneration | Missing; single-instance render lock |
| Cost tracking | Missing |
| Backup/restore (Postgres/SQLite/media/config) | Implemented; verified including safety backup |
| Installer idempotency/existing network/port/disk failures | Implemented/verified; interrupted rerun repairs |

## How it fits together

- The **FastAPI control plane** serves the React/TypeScript SPA and the `/api` routers; it stores orchestration state in PostgreSQL (`n8n_content`, schema `studio`).
- The **renderer** (`RENDERER_URL`) produces videos and QC results; the app stores video versions, render jobs, and QC reports.
- **n8n** supplies execution metadata (read from `N8N_SQLITE`); the app does not edit n8n workflow JSON or production workflows.
- **Media uploads** go to `DATA_DIR/media`; **renderer outputs** live under `RENDERS_DIR`.
- Providers (LLM/TTS/images) are server-side provider connections; the app does not return their secrets.

## Security

- HttpOnly session cookie, CSRF header on mutations, server-side RBAC (owner/admin/manager/editor/reviewer/viewer), and project membership checks.
- Provider credentials stay server-side; the API never returns secrets. Audit events record prompt/workflow/project/approval/publishing changes.
- The app is intended for a trusted private network (Tailscale/reverse proxy). Do not expose port 4100 directly to the public internet without TLS and access control.
- Treat uploaded media and renderer/n8n payloads as untrusted input; keep dependencies patched and back up the database/render volumes.

See [SECURITY.md](SECURITY.md) for private vulnerability reporting.

## Documentation

| Goal | Start here |
| --- | --- |
| Configure the stack | [Configuration](#configuration) |
| Run a first production item | [Quick Start](#quick-start) · [Workflow](#workflow) |
| Understand the data | [Data Model](#data-model) |
| Integrate with the app | [API](#api) |
| Deploy, back up, or operate | [Deployment](#deployment) |
| Install with a profile / lifecycle | [Install](#install-one-command) · [Deployment](#deployment-and-profiles) |
| Diagnose a failure | [Troubleshooting](#troubleshooting) |
| See design decisions | [Design Notes](#design-notes) |

There is no separate docs site yet; this README is the canonical guide. The table links to the reference sections below.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `STUDIO_SECRET_KEY` | Yes | Session/JWT signing; at least 32 characters. |
| `STUDIO_ENCRYPTION_KEY` | Yes | Encryption for provider/secret material; base64-encoded 32-byte key (`openssl rand -base64 32`). Legacy 64-hex values are accepted for existing installs. |
| `DATABASE_URL` | Yes | PostgreSQL DSN targeting `n8n_content` with `search_path=studio`. |
| `RENDERER_URL` | In practice | Renderer base URL, e.g. `http://100.97.201.97:8788`. |
| `RENDERER_TOKEN_FILE` | In practice | Path to the renderer bearer token. |
| `RENDERS_DIR` | In practice | Render/build output root, default `/opt/top5-render/renders`. |
| `N8N_BASE_URL` | In practice | n8n base URL, e.g. `http://n8n:5678`. |
| `N8N_SQLITE` | In practice | Path to n8n `database.sqlite`, read-only. |
| `FRONTEND_DIST` | No | Static SPA path; default `frontend/dist`. |
| `AUTO_CREATE_TABLES` | No | `1` to create tables on startup; default `1`. |
| `STUDIO_JWT_HOURS` | No | Session lifetime; default `12`. |
| `STUDIO_ORIGIN` | No | CORS origin; default `*`. |
| `STUDIO_ADMIN_PASSWORD` | Seed only | Owner password when creating the account on a fresh schema. |
| `STUDIO_MANAGER_PASSWORD` | Seed only | Manager password when creating the account on a fresh schema. |

Secrets stay server-side. The API does not return provider credentials; use a secret manager or a protected `.env` with mode `600`.

## Data Model

| Group | Tables | Notes |
| --- | --- | --- |
| Identity/access | `Org`, `User`, `ProjectMember` | Org-scoped users; project roles and membership. |
| Content | `Project`, `ProjectSettings`, `ContentItem`, `ContentVersion`, `Script`, `Storyboard` | Versioned content, scripts, and storyboards. |
| Media | `MediaAsset`, `AssetLicense` | Assets and licenses; files live outside the database. |
| Prompt | `Prompt`, `PromptVersion` | Prompt library and version history. |
| Workflow | `WorkflowTemplate`, `Workflow`, `WorkflowVersion`, `WorkflowExecution`, `WorkflowStageExecution` | Logical workflow definitions and execution state. |
| Production | `ProductionJob`, `RenderJob`, `VideoVersion`, `QCReport`, `ApprovalRecord`, `ReviewComment` | Jobs, renders, video versions, QC, approvals, comments. |
| Publishing | `PublishingJob`, `PublishingLog` | Publish attempts and logs. |
| Integrations/ops | `SocialAccount`, `ProjectSocialAccount`, `ProviderConnection`, `AIProjectConfig`, `AnalyticsSnapshot`, `AuditLog` | Accounts, provider settings, analytics, audit. |

The database stores metadata, paths, and hashes; binaries live in `DATA_DIR/media` and `RENDERS_DIR`. Status values are per aggregate; examples include content `IDEA_CREATED`, workflow executions `awaiting_approval`/`cancelled`/`failed`, and publishing `queued`/`blocked`.

## API

All routes are under `/api`; the authoritative list is the decorators in `app/routers/`. Authentication is a session cookie, and mutations require the CSRF header.

| Area | Representative endpoints | Notes |
| --- | --- | --- |
| Auth | `POST /api/auth/login`, `POST /api/auth/logout`, `GET /api/auth/me` | Session cookie; CSRF on mutations. |
| Projects | `GET/POST /api/projects`, `GET/PATCH /api/projects/{id}`, `/duplicate`, `/archive`, `/delete`, `/overview`, `/members` | RBAC and project membership. |
| Content | `GET/POST /api/content`, `GET/PATCH /api/content/{id}`, `/duplicate`, `/archive`, `/delete`, `/versions/{version}/restore`, `/script`, `/regenerate`, `/ideas` | Versioned scripts and content. |
| Review | `GET /api/review/queue`, `GET /api/review/videos/{id}`, `/versions`, `/comments`, `/decision`, `/stream`, `/download` | Review queue, player, comments, decisions. |
| Workflows | `GET /api/workflow-templates`, `GET/POST /api/projects/{id}/workflow`, `GET/PATCH /api/workflows/{id}`, `/rollback`, `/activate`, `/archive`, `/execute`, execution `/retry-failed`, `/cancel` | Logical workflow versions and executions. |
| Media | `GET /api/media`, `POST /api/media/upload`, `/media/{id}`, `/license`, `/replace`, `/assign`, `/archive` | Asset upload and lifecycle. |
| Prompts | `/api/prompts` CRUD, `/versions`, `/restore`, `/duplicate`, `/archive`, `/test`, `/assign-stage` | Prompt versioning and testing. |
| Social/publishing | `GET/POST /api/social/accounts`, `GET/POST /api/publishing`, `/publishing/{job}/retry`, `/publishing/{job}/logs` | Accounts and publishing jobs. |
| System | `GET /api/system/audit`, `/users`, `/providers`, `/status`, `/analytics` | Operations and configuration. |

Publishing behavior: without a valid approval the API returns `409 approval_required`; without a video it returns `409 no_video_to_publish`; without a platform adapter it creates the job with HTTP `201` and status `blocked`. Errors are JSON with a route-specific code/message.

## Workflow

The app owns the logical workflow definition and execution state; the renderer and n8n backends perform the work.

A project can use a workflow template (for example, Top 5 Review) with ordered stages. The shipped template is: idea → research → script → assets → storyboard → TTS → render → QC → approval → publish. The Workflow Studio edits logical workflow versions; it does not edit n8n workflow JSON.

Lifecycle:

1. Create or open a project and content item.
2. Choose or create a workflow version; execute it.
3. The app records stage progress and submits a render job to the renderer using the bearer token from `RENDERER_TOKEN_FILE`.
4. The renderer produces a video and QC result; the app stores the video version, render job, and QC report.
5. Review/approval: the review queue shows the video; comments and decisions are recorded; approval is bound to the content/video version.
6. Publishing: a publishing job is created for a social account. Without a valid approval it returns `409 approval_required`; without a platform adapter it is created as `blocked`; retries keep that state until an adapter exists.

Editing a script creates a new content version and invalidates the old approval, so publishing the old version is blocked. Failed executions can be retried or cancelled. The render path is single-instance: concurrent renders queue or fail rather than run in parallel. There is no built-in scheduler; executions are manual or driven by the existing n8n pipeline. TTS, image, and LLM providers are server-side provider connections; the app does not return their secrets.

## Deployment

- **Build/serve:** the Docker image installs Python dependencies, copies `app` and the prebuilt `frontend/dist`, and runs uvicorn on port 8000. The image does not run a frontend build.
- **Reverse proxy/TLS:** serve the app behind TLS. The current deployment uses Gately at `https://ai-studio.home.arpa`; the direct URL is tailnet-only at `http://100.97.201.97:4100`. Do not expose port 4100 directly to the public internet.
- **Persistence:** PostgreSQL holds metadata; the named `studio-data` volume persists `/opt/ai-studio/data` (uploads); `/opt/top5-render` holds render outputs; `/var/lib/n8n` is read-only for n8n metadata; the renderer token file is read-only. Back up the database and render directories.
- **Schema/migrations:** startup runs `Base.metadata.create_all` when `AUTO_CREATE_TABLES=1`; there is no Alembic migration set. The seed is idempotent. Back up before schema changes and prefer additive changes.
- **Raw `docker run`:** if you do not use compose, add a volume or bind mount for `/opt/ai-studio/data`; otherwise media uploads live only in the container layer.

Current deployment: the author's instance runs behind Gately, with PostgreSQL `n8n_content`/schema `studio`, renderer `:8788`, and the n8n container. That is one deployment, not a requirement for the code.

### Lifecycle and profiles

- `./start.sh` — start the stack from install state; wait for health; print URLs.
- `./stop.sh` — stop containers, preserve data/volumes.
- `./restart.sh` — stop/start (or use `start.sh` after `stop.sh`).
- `./update.sh` — optional pre-update backup, retag current image, rebuild, apply schema, restart, verify health; prints the pre-update tag/rollback instructions.
- `./backup.sh --output DIR` — Postgres custom dump, consistent n8n SQLite snapshot, media/renders/Caddy config/config secrets, manifest with sha256.
- `./restore.sh BACKUP_DIR` — safety backup by default, stop/restore Postgres/SQLite/media/renders/Caddy/config, restart/re-verify; never deletes without the explicit restore flow.
- `./doctor.sh` — read-only report (preflight, images, containers/health, app/Postgres/n8n/renderer, dirs, backups); exits nonzero on failures.
- `./uninstall.sh` — stop/remove containers/network; preserve data/env/state by default; `--purge-data` requires confirmation/`--yes`.
- Profiles: Quick (bundled Postgres/n8n/renderer), Production (adds Caddy/HTTPS), External (existing PostgreSQL/n8n/renderer; no duplicate services). External installs reuse a shared network when explicitly allowed; the installer refuses unrelated in-use networks unless `--allow-existing` is passed by the external flow.
- Installer options: `--profile`, `--domain`, `--acme-email`, `--data-dir`, `--app-port`, `--n8n-port`, `--n8n-url`, `--renderer-url`, `--renderer-token-file`, `--database-url`, `--n8n-data-dir`, `--renders-dir`, `--postgres/--n8n/--renderer` modes, `--pull`, `--no-seed`, `--min-disk-gb`, `--min-ram-mb`, `--noninteractive/--interactive`.

`backup.sh` and `restore.sh` cover the bundled Postgres/n8n SQLite/media/renders/Caddy/config; external Postgres/n8n/renderer are outside the bundled backup scope unless the operator backs them up separately. Production Caddy/ACME and shared-network external deployments are implemented but were not verified against a real domain/ACME in this environment; see Known Limitations.

## Known Limitations

- No live publishing adapter: jobs stop at `blocked`; TikTok/YouTube credentials and permissions are not verified.
- Single-instance render lock: concurrent executions queue or fail rather than run in parallel.
- The Workflow Studio edits logical workflow versions, not n8n workflow JSON; n8n synchronization is manual/out of scope.
- Analytics are imported snapshots; no platform ingestion job is wired yet.
- The seed is demo-specific and expects `/opt/top5-render/renders`.
- `create_all` is used, not Alembic; schema changes are manual/additive.
- The app does not render or publish itself; it depends on the renderer, n8n, and any adapter.
- The bundled renderer is a deterministic placeholder (a fixed short video), not a generative/video-render engine; real rendering requires the live renderer or a future worker system.
- No native scheduler, MCP server, webhooks, CLI, REST API v1, analytics ingestion, concurrent/remote workers, partial regeneration, or cost tracking is implemented; the existing app is manual/n8n-driven and single-instance for renders.
- Production Caddy/ACME, shared-network External installs, interrupted-install rerun, and reboot persistence were not verified on a real domain/domain DNS/reboot in this environment; Quick/lifecycle/backup/restore/update were verified on a scratch host.
- The installer's bundled renderer placeholder is not a substitute for the production renderer; use the live renderer for real videos.

## Troubleshooting

| Symptom | Check | Fix |
| --- | --- | --- |
| API returns `500` / `Unexpected server error` | Container logs, DB reachability, schema, `AUTO_CREATE_TABLES` | Restore the DB/schema; start with table creation; inspect logs. |
| `/api/health` returns `degraded` | User/project counts, `DATABASE_URL`, schema, seed | Run the seed; fix the DSN/search path; verify the database. |
| Login fails | `.env` secrets, user rows, seed passwords, cookie/CSRF settings | Recreate the account through the seed; check HTTPS/cookie domain and CSRF headers. |
| Renderer `401`/`502` | `RENDERER_URL`, token file, token validity, tailnet/network | Fix the token/path; confirm the renderer is reachable from the app. |
| No n8n executions visible | `N8N_SQLITE`, `/var/lib/n8n` mount/read-only, n8n running | Mount/read the SQLite file; verify n8n is running and the path is correct. |
| Publishing stays `blocked` or `409` | Approval/video version, platform adapter | Approve the current version; render if needed; add an adapter. |
| White page or stale UI | Hard refresh, served asset hash, container restart | Hard-refresh; rebuild/restart after bundle changes; check the served asset. |
| Media upload fails | Disk space, permissions, `studio-data` volume, `DATA_DIR` | Check space/permissions; ensure the volume is mounted. |
| Workflow execution stuck | Render lock, renderer logs, execution status | Cancel/retry; check the renderer; remember renders are single-instance. |

## Design Notes

- **Control plane/data plane split:** the app stores configuration and orchestration state; the renderer and n8n do the work. This avoids duplicate rendering/publishing and keeps the app deployable as a single service.
- **Modular monolith:** domain routers and integration services keep the deployment simple; no microservices or distributed queue are required.
- **Version/approval binding:** content/script versions and approvals are linked so a stale edit cannot be published under an old approval.
- **Idempotent seed:** re-running the seed is safe for existing rows; the demo data is tied to the existing render assets.
- **Rejected patterns:** direct n8n JSON edits, parallel renders, and live publishing without an adapter. The first risks corrupting the source pipeline; the second needs a real concurrency/lock story; the third needs verified platform credentials.
- **Repository layout:** `app/` is the FastAPI backend; `frontend/src` is the React/TypeScript source; `frontend/dist` is the prebuilt SPA used by the image; `app/seed.py` is the idempotent demo seed; `compose.yml` and `Dockerfile` define the service.
- **Frontend build:** the source is included for reference; the image uses `frontend/dist`. This export does not include the original Vite `package.json`/lockfile, so rebuilding the frontend requires the original toolchain.

## Development

The repository is a Python/FastAPI service plus a prebuilt React SPA. There is no root `package.json`; the image uses `frontend/dist`.

```bash
git clone --single-branch https://github.com/hungpt99-dev/ai-content-studio.git
cd ai-content-studio
python -m compileall app
docker compose build
docker compose up -d
curl -fsS http://127.0.0.1:4100/api/health
```

See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution workflow and [source setup](CONTRIBUTING.md#source-setup) for the development loop.

## Community

Use [GitHub Issues](https://github.com/hungpt99-dev/ai-content-studio/issues) for bugs and feature requests. See [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution workflow and [SECURITY.md](SECURITY.md) for private vulnerability reports.

This project is maintained by its owner as a homelab tool. There is no foundation, paid tier, hosted service, or sponsor program.

## License

No license file is included. By default, all rights are reserved; reuse requires permission from the owner. Third-party components (FastAPI, React, PostgreSQL, etc.) retain their own licenses; see their respective projects.