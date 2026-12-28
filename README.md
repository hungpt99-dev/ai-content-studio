# AI Content Studio

A production-oriented control plane for multi-project AI short-video production.

AI Content Studio is a multi-project console for AI short-video teams. It manages projects, scripts, storyboards, prompts, workflows, media, reviews, approvals, and publishing intent in one place. It is the control plane: it stores orchestration state and calls the existing renderer and n8n services; it does not render video or publish to social platforms itself.

The service is running and smoke-tested in the author's deployment (health, login, project/content pages, production queue, and the approval gate). A fresh generic deployment and live publishing are not verified; publishing is intentionally blocked until a platform adapter exists.

Current stack: Python 3.12, FastAPI, React + TypeScript, PostgreSQL, Docker.

![AI Content Studio dashboard](docs/dashboard.png)

*Dashboard in the author's deployment.*

<details>
<summary>Contents</summary>

- [Features](#features)
- [Architecture](#architecture)
- [Quick Start](#quick-start)
- [Configuration](#configuration)
- [Data Model](#data-model)
- [API](#api)
- [Workflow](#workflow)
- [Deployment](#deployment)
- [Known Limitations](#known-limitations)
- [Troubleshooting](#troubleshooting)
- [Design Notes](#design-notes)
- [Contributing](#contributing)
- [License](#license)

</details>

## Features

- **Multi-project production** — independent projects with strategy, prompts, workflows, media, social accounts, members, and roles; access is enforced by project membership and global roles.
- **Versioned scripts and storyboards** — create, edit, duplicate, archive, and restore versions; regeneration creates a new version, and approvals are bound to the current version.
- **Workflow orchestration** — logical workflow templates and ordered stages, execution history, stage status, retries, and cancellation. The shipped Top 5 template runs idea → research → script → assets → storyboard → TTS → render → QC → approval → publish.
- **Review and approval** — review queue, video player, comments, decisions, approval records, and approval invalidation when content changes.
- **Media and assets** — uploads, licenses, replacements, assignments, rendered video versions, QC reports, and review comments.
- **Prompt library** — prompts with versions, restore, duplicate, archive, test, and stage assignment.
- **Publishing and social** — social accounts, publishing jobs, retries, and job logs; jobs stay blocked without a valid approval or platform adapter.
- **Operations** — audit events, analytics snapshots, provider connections, system status, and server-side RBAC.

## Architecture

```text
Browser (React + TypeScript SPA)
  |  HttpOnly session cookie + CSRF header
  v
FastAPI control plane (routers, services, static SPA)
  |  SQLAlchemy / psycopg
  v
PostgreSQL  n8n_content, schema studio
  ^
  |  read-only SQLite
n8n execution metadata
  |
  +--> renderer (:8788)  -->  rendered videos / build dirs
```

The API serves the built SPA from `frontend/dist`. Media uploads are written under `DATA_DIR/media` (default `/opt/ai-studio/data/media`); renderer outputs live under `RENDERS_DIR` (default `/opt/top5-render/renders`). The database stores metadata, paths, and hashes, not the media binaries.

The app is a control plane, not a render engine. It submits render jobs, reads n8n execution metadata from SQLite read-only, and records production/QC/approval/publishing state. It does not modify n8n workflow JSON or production n8n workflows.

## Quick Start

This service expects the surrounding homelab stack: PostgreSQL with the `studio` schema, a renderer, n8n, and a shared Docker network. It is not a zero-setup all-in-one image.

1. **Prerequisites**
   - Docker Engine and Compose v2.
   - PostgreSQL database `n8n_content` with a `studio` schema/search path.
   - A renderer reachable at `RENDERER_URL` and n8n reachable at `N8N_BASE_URL`.
   - Host paths used by the deployment: `/opt/top5-render`, `/var/lib/n8n/database.sqlite`, `/etc/top5-render/token`.
   - A Docker network named `edge` (the compose file declares it as external).

2. **Clone**
   ```bash
   git clone https://github.com/hungpt99-dev/ai-content-studio.git
   cd ai-content-studio
   ```

3. **Configure**
   ```bash
   cp .env.example .env
   chmod 600 .env
   openssl rand -hex 32   # use for STUDIO_SECRET_KEY and STUDIO_ENCRYPTION_KEY
   ```
   Edit `.env` and replace every placeholder. At minimum set:
   - `STUDIO_SECRET_KEY`, `STUDIO_ENCRYPTION_KEY`
   - `DATABASE_URL` (PostgreSQL DSN with `?options=-csearch_path%3Dstudio`)
   - `RENDERER_URL`, `RENDERER_TOKEN_FILE`, `RENDERS_DIR`
   - `N8N_BASE_URL`, `N8N_SQLITE`
   - `STUDIO_ADMIN_PASSWORD`, `STUDIO_MANAGER_PASSWORD` (seed-only)

   Never commit `.env` or real tokens.

4. **Build and start**
   ```bash
   docker network create edge 2>/dev/null || true
   docker compose build
   docker compose up -d
   ```
   The compose file binds `${TAILSCALE_IP:-100.97.201.97}:4100:8000` and expects the host paths above. For another host, change the IP/port and volumes. It includes a named `studio-data` volume for `/opt/ai-studio/data`.

5. **Seed**
   ```bash
   docker exec ai-studio python -m app.seed
   ```
   The seed is idempotent and creates the org, users, workflow templates, and demo projects/content/renders. It expects `/opt/top5-render/renders`; adapt or skip it on an empty deployment. On a fresh schema, the seed requires the two `STUDIO_*_PASSWORD` values; re-running with existing users does not change passwords.

6. **Verify**
   ```bash
   curl -fsS http://127.0.0.1:4100/api/health
   ```
   Expect JSON with `status: ok`, database counts, and n8n visibility. Open the UI and log in with the credentials you set. The health endpoint is not a full render/publish test.

7. **First production run**
   Create or open a project, add content, choose a workflow version, execute it, and follow render → QC → approval → publishing. See [Workflow](#workflow).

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

## Contributing

- Keep secrets out of commits; `.env` is ignored, and no tokens, passwords, or rendered media should be committed.
- Run `python -m compileall app` and rebuild/test the image; smoke-test `/api/health` and the key project/content/workflow routes.
- Update the README/architecture when API, deployment, or data-model behavior changes.
- Rebuild `frontend/dist` and commit it when UI changes; the container uses the prebuilt assets. Keep source and dist in sync.
- Report configured, built, and live-tested states separately; do not claim end-to-end success from a build alone.

## License

No license file is included. By default, all rights are reserved; reuse requires permission from the owner.