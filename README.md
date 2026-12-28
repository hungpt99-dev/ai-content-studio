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

**Status.** Running and smoke-tested in the author's deployment (health, login, project/content pages, production queue, approval gate). A fresh generic deployment and live publishing are not verified; publishing is intentionally blocked until an adapter exists.

**Telemetry.** No update checks or telemetry are built in; the app calls only the renderer, n8n, and provider endpoints you configure.

[Live app](https://ai-studio.home.arpa) · [GitHub](https://github.com/hungpt99-dev/ai-content-studio) · [Contributing](CONTRIBUTING.md) · [Security](SECURITY.md)

## Install

This service expects the surrounding homelab stack: PostgreSQL with the `studio` schema, a renderer, n8n, and a shared Docker network. It is not a zero-setup all-in-one image.

**Preferred path: Docker Compose** on the existing host.

```bash
git clone https://github.com/hungpt99-dev/ai-content-studio.git
cd ai-content-studio
cp .env.example .env
chmod 600 .env
# Edit .env: set the two keys, DATABASE_URL, renderer/n8n paths, and seed passwords.
docker network create edge 2>/dev/null || true
docker compose up -d
docker exec ai-studio python -m app.seed
```

**Alternative: run the API directly.** Use Python 3.12 with a reachable PostgreSQL, renderer, and n8n. The image and Compose path are the supported deployment; see [CONTRIBUTING.md](CONTRIBUTING.md#source-setup) for the source setup.

**Three-command path to the Control UI:**

1. `cp .env.example .env` and fill in secrets, `DATABASE_URL`, renderer/n8n paths, and seed passwords.
2. `docker compose up -d`.
3. `docker exec ai-studio python -m app.seed`, then open the live app URL and log in.

## Quick start

After the stack is up, seed a fresh schema and verify the service:

```bash
docker exec ai-studio python -m app.seed
curl -fsS http://127.0.0.1:4100/api/health
```

The seed is idempotent and creates the org, users, workflow templates, and demo projects/content/renders. It expects `/opt/top5-render/renders`; adapt or skip it on an empty deployment. On a fresh schema it requires `STUDIO_ADMIN_PASSWORD` / `STUDIO_MANAGER_PASSWORD`; re-running with existing users does not change passwords.

Open the live app, log in with the credentials you set, create or open a project, add content, choose a workflow version, and execute it. The health endpoint is not a full render/publish test; live publishing is not enabled until an adapter exists.

## Features

- **Multi-project production** — independent projects with strategy, prompts, workflows, media, social accounts, members, and roles; access is enforced by project membership and global roles.
- **Versioned scripts and storyboards** — create, edit, duplicate, archive, and restore versions; regeneration creates a new version, and approvals are bound to the current version.
- **Workflow orchestration** — logical workflow templates and ordered stages, execution history, stage status, retries, and cancellation. The shipped Top 5 template runs idea → research → script → assets → storyboard → TTS → render → QC → approval → publish.
- **Review and approval** — review queue, video player, comments, decisions, approval records, and approval invalidation when content changes.
- **Media and assets** — uploads, licenses, replacements, assignments, rendered video versions, QC reports, and review comments.
- **Prompt library** — prompts with versions, restore, duplicate, archive, test, and stage assignment.
- **Publishing and social** — social accounts, publishing jobs, retries, and job logs; jobs stay blocked without a valid approval or platform adapter.
- **Operations** — audit events, analytics snapshots, provider connections, system status, and server-side RBAC.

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
| Diagnose a failure | [Troubleshooting](#troubleshooting) |
| See design decisions | [Design Notes](#design-notes) |

There is no separate docs site yet; this README is the canonical guide. The table links to the reference sections below.

## Configuration

| Variable | Required | Purpose |
| --- | --- | --- |
| `STUDIO_SECRET_KEY` | Yes | Session/JWT signing; at least 32 characters. |
| `STUDIO_ENCRYPTION_KEY` | Yes | Encryption for provider/secret material; 64 hex characters. |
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

## Known Limitations

- No live publishing adapter: jobs stop at `blocked`; TikTok/YouTube credentials and permissions are not verified.
- Single-instance render lock: concurrent executions queue or fail rather than run in parallel.
- The Workflow Studio edits logical workflow versions, not n8n workflow JSON; n8n synchronization is manual/out of scope.
- Analytics are imported snapshots; no platform ingestion job is wired yet.
- The seed is demo-specific and expects `/opt/top5-render/renders`.
- `create_all` is used, not Alembic; schema changes are manual/additive.
- The app does not render or publish itself; it depends on the renderer, n8n, and any adapter.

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