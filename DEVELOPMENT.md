# Aventisia Avintra Monorepo

This repository contains the source code, shared libraries, clients, and deployment configuration for **Aventisia Avintra**, an automation, AI, and workflow orchestration platform.

## Repository Structure

```
.
├── apis/                       # Backend APIs and services
│   ├── WorcBackend-legacy/     # The active .NET 8 backend (AccountsAPIs, WorkspaceAPIs, GlobalAdminAPIs, AspNetToolkit)
│   ├── llmpipeline/            # FastAPI Python service for text extraction, OCR, LLM pipelines
│   └── corsair/                # Corsair app-integration service
│
├── clients/                    # Frontend and desktop applications
│   ├── web-apps/               # Turborepo + npm workspaces (Vite + React + TypeScript)
│   │   ├── apps/accounts       # Identity / accounts web app
│   │   ├── apps/workspace      # Workspace / flow builder web app
│   │   ├── apps/studio         # Studio / admin web app
│   │   ├── apps/global-admin   # Global Admin web app for on-prem tenants
│   │   ├── apps/desktop-app    # Tauri-based cross-platform desktop app
│   │   └── packages/*          # Shared packages (ui, layout, ui-editors, eslint-config, etc.)
│   ├── RunnerApp/              # .NET 8 autonomous workflow runner (Windows / Linux / macOS)
│   ├── UIInspector/            # Windows UI Automation inspector (WPF / .NET Framework 4.8)
│   └── docs/                   # Nextra-based documentation site
│
├── shared/                     # Shared cross-platform .NET libraries
│   ├── ExecutorLibrary/        # Flow execution engine
│   ├── NodeLibrary/            # Node definitions and execution strategies
│   └── NodeToJson/             # Node-to-JSON conversion utility
│
├── tests/                      # Test collections
│   └── bruno/                  # Bruno API test collections
│
├── scripts/                    # Setup, worktree, secret-scan and release-version scripts
│
└── deploy/                     # Deployment assets
    ├── docker/                 # Docker Compose stack, deploy script and self-hosting guide
    ├── livekit/                # Local LiveKit server for voice development
    └── nginx/                  # Nginx reverse proxy / static file server
```

## Custom HTTP Headers

The platform uses a set of custom `X-...` HTTP request/response headers to carry cross-cutting context
(app identity, tenant/space/env scoping, auth, client attribution, correlation, and streaming behavior)
between clients, the reverse proxy, and the backend services. This is the single reference for what each
header means and where it is set and read, so you don't have to grep across the .NET APIs, the Python LLM
Pipeline, nginx, and the web apps.

> Scope: this table covers **platform-defined** custom headers only. Third-party provider headers
> (e.g. `X-GitHub-*`, `X-Hub-Signature-256`, `X-Razorpay-Signature`), reverse-proxy headers
> (`X-Forwarded-For`, `X-Forwarded-Proto`), and standard security headers
> (`Strict-Transport-Security`, `X-Content-Type-Options`, `X-Frame-Options`, ...) are defined elsewhere and are **not** listed here.

| Header                                        | Direction | Purpose                                                                                                                                               | Set / read in                                                                                                                                                                                                                             |
| --------------------------------------------- | --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `X-App-Context`                               | Request   | Identifies which frontend app (workspace, studio, etc.) the request comes from so role/app scoping applies.                                           | Set: `clients/web-apps/apps/workspace/react-toolkit/lib/axios-instance.ts`. Read: `apis/WorcBackend-legacy/AspNetToolkit/Utils/PlatformAppHeaderUtil.cs`.                                                                                |
| `X-Space-Id`                                  | Request   | Space scoping for multi-space tenants. Omitted/"Central" for the central space.                                                                       | Resolve: `apis/WorcBackend-legacy/AspNetToolkit/Middleware/TenantResolver.cs`. Set: `*/src/utils/space-headers.ts` (workspace, studio), `clients/RunnerApp/RunnerApp.Core/BackendHttpClient.cs`.                                          |
| `X-Env-Type`                                  | Request   | Deployment env scoping (`dev`/`prod`) for config, vault/credential lookups, and LLM resource resolution.                                              | Resolve: `AspNetToolkit/Middleware/TenantResolver.cs`. Helper: `shared/NodeLibrary/NodeLibrary.Core/Helpers/NodeHttpHeaders.cs`.                                                                                                          |
| `X-TENANT-ID` / `X-Tenant-Id`                 | Request   | Tenant identification for SuperAdmin/API-key/webhook endpoints where no user JWT is present. Canonical spelling: `X-TENANT-ID`.                       | Read: `AspNetToolkit/Middleware/TenantResolver.cs`, `WorkspaceAPIs/Features/MachineAuth/Service/MachineAuthService.cs`, `WorkspaceAPIs/.../WebhookController.cs`. Set: `AccountsAPIs/.../ManageTenantService.ee.cs`, `BackendHttpClient.cs`. |
| `X-API-KEY`                                   | Request   | API-key **internal** auth for machine/webhook/queue-write service endpoints.                                                                         | Read: `WorkspaceAPIs/Attributes/ApiKeyAuthorizeAttribute.cs`. Set: `BackendHttpClient.cs`, Bruno collections.                                                                                                                              |
| `X-Queue-Run-Claim`                           | Request   | Server-signed, short-lived claim that lets a running agent job's queue nodes act on its assigned queues.                                              | Set: `shared/NodeLibrary/NodeLibrary.Core/Helpers/NodeHttpHeaders.cs`. Read: `WorkspaceAPIs/Features/Orchestrator/QueueAccess/QueueRunClaimHelper.cs`.                                                                                   |
| `X-Api-Key`                                   | Request   | API-key for **outbound connector/webhook** calls (webhook-triggered flows). A different auth path than `X-API-KEY`. | Read/set: `WorkspaceAPIs/.../WebhookController.cs`.                                                                                                                      |
| `X-OnPrem-Tenant-Id`, `X-OnPrem-Instance-Key` | Request   | On-prem instance validation / metadata handshake for GlobalAdmin flows.                                                                               | Set: `AccountsAPIs/Setup/Services/InstanceService.cs`, `AspNetToolkit/Extensions/EnvironmentConfigurationExtension.cs`.                                                                                                                   |
| `X-Client-Type`, `X-Client-Version`           | Request   | Attribute job execution to the desktop client type/version (complements `User-Agent`). Only sent under Tauri (`IS_TAURI`).                            | Set: `clients/web-apps/packages/ui/src/lib/axios-instance.ts`. Read: `WorkspaceAPIs/Helpers/ClientContextResolver.cs`.                                                                                                                    |
| `X-Tenant-Scope`                              | Request   | Opts into tenant-less/"central" uploads of public files and templates (value `"Scope1"`).                                                             | Read: `AspNetToolkit/Services/Implementions/UploadFileService.cs`. Set: file-upload & template `.apis.ts` in studio/workspace.                                                                                                            |
| `X-Database-Name`                             | Request   | Tenant/database selection in the vector-store layer (LLM Pipeline only); required by `database.py`.                                                   | Read: `apis/llmpipeline/app/core/database.py`.                                                                                                                                                                                            |
| `X-Request-Id` / `x-request-id`               | Both      | Request correlation/tracing across the LLM Pipeline (echoed on responses; generated when absent).                                                     | `apis/llmpipeline/app/main.py`.                                                                                                                                                                                                           |
| `X-Job-Id`                                    | Response  | Correlates an SSE streaming response (LLM/STT/TTS) to a job.                                                                                          | Set: `apis/llmpipeline/app/features/{litellm,llm_providers,stt_providers,tts_providers}/.../routes.py`.                                                                                                                                   |
| `X-Accel-Buffering`                           | Response  | Disables nginx proxy buffering for SSE streaming chat (nginx directive echo).                                                                         | Set: `WorkspaceAPIs/Features/Chats/StreamingChat/StreamingChatController.cs`.                                                                                                                                                             |

### Notes

- **Case-insensitivity**: HTTP header names are case-insensitive, but source code spells some of them
  inconsistently (`X-TENANT-ID` vs `X-Tenant-Id`; `X-API-KEY` vs `X-Api-Key`). The canonical spellings above
  are what new code should use.
- **`X-API-KEY` vs `X-Api-Key`** are two distinct auth paths (internal machine/webhook auth vs outbound
  connector API keys) — do not conflate them.
- **Conditional headers**: `X-Client-Type`/`X-Client-Version` are only sent from the desktop app (Tauri).
  `X-Database-Name` is LLM-Pipeline-only. `X-Accel-Buffering` is nginx-specific.
- Canonical resolvers: `AspNetToolkit/Middleware/TenantResolver.cs` (space/env/tenant), and the outbound
  helper `shared/NodeLibrary/NodeLibrary.Core/Helpers/NodeHttpHeaders.cs`.

## Quick Start

### Prerequisites

- [.NET 8 SDK](https://dotnet.microsoft.com/download/dotnet/8.0)
- [Node.js 22+](https://nodejs.org/) with npm
- [Python 3.12](https://www.python.org/) (for `llmpipeline`)
- [Rust stable](https://rustup.rs/) and the [Tauri system prerequisites](https://v2.tauri.app/start/prerequisites/) (for the `desktop-app` Tauri shell)
- [Docker](https://www.docker.com/) (for containerized builds)

### Running Local Development

The whole local stack runs with [dekit](https://dekit.run) from `dekit.yaml`; its header lists the everyday commands.

```sh
./scripts/initial-setup.sh   # once (initial-setup.ps1 on Windows): env files, dependencies, dekit, gitleaks hook
dekit up             # start every service
dekit attach         # watch them; select a service and press r to restart it
```

To run services one at a time instead:

```sh
# Web apps monorepo
npm --prefix clients/web-apps install
npm --prefix clients/web-apps run dev

# .NET backend
dotnet run --project apis/WorcBackend-legacy/AccountsAPIs
dotnet run --project apis/WorcBackend-legacy/WorkspaceAPIs

# LLM Pipeline Python API
cd apis/llmpipeline
python -m venv venv
source venv/bin/activate  # On Windows: venv\Scripts\activate
pip install -r requirements.txt
ENV=local python dev.py
```

The Global Admin APIs are not in the dekit stack. Setup creates their `.env.local`; with PostgreSQL running and a `GlobalAdminDb` database, run `cd apis/WorcBackend-legacy/GlobalAdminAPIs && ASPNETCORE_ENVIRONMENT=Localhost dotnet run --no-launch-profile` (port 4004, Swagger at `/swagger`).

**Slide previews.** Install LibreOffice Impress and poppler (`sudo apt install libreoffice-impress poppler-utils`) for `apis/llmpipeline`; a Home chat deck then shows as slide pictures. Tests: `cd apis/llmpipeline && ENV=local python -m pytest tests/test_slide_previews.py` (needs `soffice`, `pdftoppm`, `pdfinfo` on the path).

**Code sandbox (Commercial chat).** `dekit up` starts the sandbox service (`dekit start sandbox_api` alone) on port 4007 with `SANDBOX_RUNTIME=runc` (plain Docker, not gVisor, so development only: it warns on start). It needs a running Docker (Podman does not work: it rejects the `uid=` option of the sandbox's tmpfs mount) and the image built once: `docker build -t avintra-sandbox:dev deploy/docker/sandbox`. `scripts/initial-setup.sh` generates `SANDBOX_API_TOKEN` for it and for `apis/llmpipeline`, whose `.env.example` already sets `SANDBOX_ENABLED=true`; use a Commercial tenant (`ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY`) to offer `run_python` in Home chat. One sandbox serves every checkout, because it removes all sandbox containers of its engine when it starts, so keep one running at a time; on a machine set up with `scripts/wt-deploy.sh` the baseline runs it (through `sg docker`, so a login that predates joining the `docker` group still works) and worktree slots use it. Tests need no Docker: `cd apis/sandbox && python -m pytest` and `cd apis/llmpipeline && python -m pytest tests/test_sandbox_tool.py`. Containment checks need a real server: `tests/sandbox/run-security-checks.sh`.

> See the individual `README.md` files inside each service directory for detailed setup, build, and run instructions.

### Voice agent (LiveKit)

Voice sessions use [LiveKit](https://livekit.io) for WebRTC. On the backend, only `llmpipeline`
talks to LiveKit (tokens, rooms, and the agent worker) through the official `livekit-api` SDK;
WorkspaceAPIs reaches it through the existing `LLMPIPELINE_API_BASE_URL`. LiveKit is the dekit
service `livekit` (`scripts/livekit.mjs`, which runs `deploy/livekit/docker-compose.yml`), so
`dekit up` starts it and `dekit down` stops it. It needs a running Docker, or Podman with its API
socket on (`systemctl --user enable --now podman.socket`). One server serves every checkout: when
port 7880 is already served, the service uses that server instead of starting another.

```sh
curl http://localhost:7880  # health check: OK
```

`scripts/initial-setup` copies `deploy/livekit/.env.example` to
`deploy/livekit/.env`; set `LIVEKIT_NODE_IP` there to the host's LAN IPv4 when
another device (a phone, a second machine) must join a call, not `127.0.0.1`.
Update it when DHCP changes the address. Call recording runs inside the
llmpipeline voice worker, which uploads the OGG to the Azure account in
`AZURE_BLOB_STORAGE_CONNECTION_STRING`, so the worker needs outbound HTTPS to
that account; no Egress or Redis container is required.

`llmpipeline_apis` starts the voice worker automatically when `LIVEKIT_WS_URL`,
`LIVEKIT_API_KEY`, and `LIVEKIT_API_SECRET` are set in `apis/llmpipeline/.env.local`
(see `.env.example`); no separate worker command is needed. The worker shares the
llmpipeline venv, settings, chat engine, and process lifecycle, and joins only
dispatched rooms.

The dev server uses LiveKit's documented `devkey` / `secret` pair. Local ports are
7880/tcp (HTTP and WebSocket signaling), 7881/tcp and 7882/udp (WebRTC media). When
the APIs are reached directly rather than through nginx, set
`WORKSPACE_API_URL=http://localhost:4001/api` in the same file so the worker can fetch
the resolved agent settings. The full session contract, event/error codes, cleanup
rules, and latency/test commands are in
`apis/llmpipeline/app/features/voice_sessions/README.md`.

To use LiveKit Cloud instead, set `LIVEKIT_WS_URL=wss://<project>.livekit.cloud` and
`LIVEKIT_HTTP_URL=https://<project>.livekit.cloud` (either one is enough; the other is
derived) plus that project's API key pair in the process environment, and keep
`SSL_VERIFY=true`. Clients connect to the cloud `wss://` URL directly, so nginx needs no
WebSocket proxy for voice sessions.

Allow outbound `*.livekit.cloud` TCP 443, `*.turn.livekit.cloud` TCP 443,
`*.host.livekit.cloud` UDP 3478, and (recommended) all hosts UDP 50000-60000. Without the
TURN/UDP rows the room joins but media never establishes, and the call ends. The
self-hosted compose file above is local-only and must not run in production. The Docker
stack in `deploy/docker/` instead runs its own LiveKit server, which the host nginx
proxies at `/livekit/` (`deploy/docker/HOSTING.md`).

## Secret Scanning

[gitleaks](https://github.com/gitleaks/gitleaks) blocks commits and CI builds that contain credentials. `scripts/initial-setup.sh` installs the pinned binary and enables the pre-commit hook (`core.hooksPath=scripts/hooks`), which scans staged changes; the Docker images workflow installs the same pinned binary, scans the full history before building, and stops on a finding.

```sh
./scripts/secret-scan.sh            # full history (what CI runs)
./scripts/secret-scan.sh --staged   # staged changes (what the hook runs)
```

- False positive: end the flagged line with a `gitleaks:allow` comment. Never use it, `--no-verify`, or `.gitleaksignore` to get a real secret past the scan; remove the secret and rotate it.

## Docker Build & Push

Every push to `main` or `uat` builds and pushes all images to Docker Hub through `.github/workflows/docker-images.yml`, tagged `sha-<7-char commit>` from `main` and `uat-sha-<7-char commit>` (staging web builds) from `uat`; UAT runs the `uat` images and deploys them on every push; the production servers run `main`'s, deployed by hand with the **Deploy production** workflow (`deploy/docker/HOSTING.md`). To build by hand, log in to Docker Hub if you push:

```sh
sudo docker login -u aventisia
```

### 1. Build Docker images from the repository root

The images build the web apps themselves. The full list of images and build commands is in `.claude/skills/build-docker-images/SKILL.md`; the common ones:

```sh
# Web apps as a static server on port 8080, the image the Docker stack runs (amd64 only)
sudo docker build --platform linux/amd64 -f deploy/docker/web.Dockerfile --target frontend -t aventisia/avintra-frontend:<tag> .

# Edge nginx: web apps over HTTPS, proxying the APIs (amd64 only)
sudo docker build --platform linux/amd64 -f deploy/docker/web.Dockerfile --target edge -t aventisia/avintra-edge:<tag> .

# Legacy .NET APIs
sudo docker build -f apis/WorcBackend-legacy/AccountsAPIs/Dockerfile -t aventisia/avintra-accounts-api:<tag> .
sudo docker build -f apis/WorcBackend-legacy/WorkspaceAPIs/Dockerfile -t aventisia/avintra-workspace-api:<tag> .

# LLM Pipeline, Corsair and the code sandbox
sudo docker build -f apis/llmpipeline/Dockerfile -t aventisia/avintra-llmpipeline-api:<tag> apis/llmpipeline
sudo docker build -f apis/corsair/Dockerfile -t aventisia/avintra-corsair-api:<tag> apis/corsair
sudo docker build -f apis/sandbox/Dockerfile -t aventisia/avintra-sandbox-api:<tag> apis/sandbox
sudo docker build -f deploy/docker/sandbox/Dockerfile -t aventisia/avintra-sandbox:<tag> deploy/docker/sandbox
```

### 2. Push images

```sh
sudo docker push aventisia/avintra-frontend:<tag>
sudo docker push aventisia/avintra-edge:<tag>
sudo docker push aventisia/avintra-accounts-api:<tag>
sudo docker push aventisia/avintra-workspace-api:<tag>
sudo docker push aventisia/avintra-llmpipeline-api:<tag>
sudo docker push aventisia/avintra-corsair-api:<tag>
sudo docker push aventisia/avintra-sandbox-api:<tag>
sudo docker push aventisia/avintra-sandbox:<tag>
```

## Deployment notes (upgrade behaviour)

These changes affect an existing deployment the next time it boots.

- **Community edition is detected from the identity variables.** A deployment with both
  `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` runs as a paid edition and is validated by GlobalAdmin;
  a deployment with neither runs as Community. `ON_PREM_EDITION` is no longer read and can be removed
  from existing environments.
  - Both identity variables blank: Community, with a startup warning on stderr.
  - One identity variable set:
    `Refusing to start: <variable> is set but <other variable> is missing. Set both identity variables for a paid deployment, or unset both to run the Community edition.`
- **Startup seeding moves the host workspace up an edition.** A new database gets the default plan and the
  default tenant's subscription for the running edition: Community 1 space and 1 day of history retention,
  Enterprise 365 days, Commercial 30 days (its own workspace sits on the Pro yearly INR plan). On restart under
  a higher edition (Community → Enterprise → Commercial), the host subscription moves to the new edition's
  default plan with that plan's current limits and credit allowance; existing plan rows, including seeded,
  admin-added and admin-edited plans, are left untouched. A restart under the same or a lower edition leaves
  the subscription, its plan and its stored limits alone; a paid boot still corrects drift between the host
  plan and its subscription, while a Community boot never rewrites stored limits, so a deployment booted
  without its identity variables cannot downgrade them.
- **History retention is enforced in code for Community and stored for paid editions.** The jobs list, job
  execution logs (list and detail), node execution logs, and flow version history (list, by-id, clone)
  serve a rolling window: one day on a Community deployment, whatever the subscription row says, so a
  Community install cannot widen its history by editing its own database; unlimited on a paid deployment,
  whose cleanup job purges at the stored `HistoryRetentionDays`. The daily cleanup job follows the stored
  value (`int.MaxValue` means no purge, a stored 0 is treated as one day) and never applies the Community
  cap, so a paid database booted without its identity variables keeps its history.
- **Branding colours accept only hex, `rgb()` and `rgba()`.** `hsl()`/`hsla()` values are now invalid: a
  `BRANDING_*_COLOR` using hsl is ignored at startup with a warning and that property keeps its built-in
  default colour (the other colours still apply). Convert existing hsl values to hex or rgb before
  upgrading. Accepted: `#RGB`, `#RGBA`, `#RRGGBB`, `#RRGGBBAA`, `rgb(r,g,b)` and `rgba(r,g,b,a)` with
  comma-separated integer channels 0-255 and alpha 0-1.
- **SSO login state is per-process.** The Microsoft Entra login `state` lives 10 minutes in the
  AccountsAPIs process memory, so a deployment running more than one AccountsAPIs replica needs sticky
  sessions. A callback that lands on another replica is rejected as unknown state and the user must sign
  in again.

## Documentation

- Project overview and per-service instructions are available in each service directory's `README.md`.
- API test collections are located under `tests/bruno/` and can be opened with [Bruno](https://www.usebruno.com/).
- Product documentation is built from `clients/docs/` using [Nextra](https://nextra.site/).

## Versioning

The **Desktop app** and **Runner app** share a single version, sourced from the latest **git tag** (`v<X.Y.Z>`, e.g. `v0.1.86`). The version is written into the files that need a literal string at build time by `scripts/release-version.sh` (Linux/macOS) or `scripts/release-version.ps1` (Windows).

```sh
# Resolve the version from the latest git tag and write it everywhere
./scripts/release-version.sh            # Linux/macOS
.\scripts\release-version.ps1           # Windows

# Override with an explicit version
./scripts/release-version.sh 0.2.0
.\scripts\release-version.ps1 0.2.0

# Print the resolved version only
./scripts/release-version.sh --show
```

The script updates:

- `clients/RunnerApp/RunnerApp.Windows/RunnerApp.Windows.csproj` — `<Version>` + `<InformationalVersion>` (source of truth for publish scripts)
- `clients/RunnerApp/RunnerApp.Linux/RunnerApp.Linux.csproj` — `<Version>` + `<InformationalVersion>`
- `clients/RunnerApp/RunnerApp.macOS/RunnerApp.macOS.csproj` — `<Version>` + `<InformationalVersion>`
- `clients/web-apps/apps/desktop-app/src-tauri/Cargo.toml` — `version`
- `clients/web-apps/apps/desktop-app/src-tauri/Cargo.lock` — the `app` package entry
- `clients/web-apps/apps/desktop-app/src-tauri/tauri.conf.json` — `version` + `userAgent`
- `clients/web-apps/apps/desktop-app/package.json` — `version`

The desktop-app publish scripts run the release script automatically before `npx tauri build`. The RunnerApp `publish-ci.sh` already reads `<Version>` from the `.csproj` to name its artifact. Pushing the tag also releases the Docker images: `.github/workflows/docker-images.yml` retags the commit's `sha-` images as `<X.Y.Z>` and `latest`, except `avintra-frontend`, which it rebuilds with the release version in the Workspace sidebar. Self-hosted servers deploy by version.

### Usage going forward

The version is driven by git tags — you never edit the version strings by hand. To cut a new release:

```sh
# 1. Create a release tag on a main commit whose Docker images CI has already built (Desktop + Runner share this version)
git tag v0.1.87

# 2. Write the version into all target files
./scripts/release-version.sh            # Linux/macOS
.\scripts\release-version.ps1           # Windows

# 3. Build/publish the Desktop app (runs the release script automatically)
#    macOS:   ./clients/web-apps/apps/desktop-app/scripts/publish-and-upload-macos.sh
#    Windows: .\clients\web-apps\apps\desktop-app\scripts\publish-and-upload-windows.ps1
#    Linux:   ./clients/web-apps/apps/desktop-app/scripts/publish-and-upload-linux.sh

# 4. Build/publish the Runner app (reads <Version> from the .csproj)
bash clients/RunnerApp/RunnerApp.Linux/publish-ci.sh   # produces AvintraRunnerApp_<ver>_linux-x64.zip

# 5. Push the tag so CI and other developers see it
git push origin v0.1.87
```

**Release checklist:**

1. **Tag first** — the tag is the single source of truth. Use `v<X.Y.Z>` (e.g. `v0.1.87`) on a `main` commit whose `sha-` Docker images already exist, since the release retags them (the frontend is rebuilt instead).
2. **Run the release script** — it writes the version into `RunnerApp.Windows.csproj` (and `RunnerApp.Linux.csproj` / `RunnerApp.macOS.csproj`), `Cargo.toml`, `Cargo.lock`, `tauri.conf.json`, and `desktop-app/package.json`.
3. **Build the Desktop app** — the desktop-app publish scripts (`clients/web-apps/apps/desktop-app/scripts/`) already call the release script before `npx tauri build`, so this step is automatic.
4. **Publish the Runner app** — `RunnerApp.Linux/publish-ci.sh` derives the artifact name from `<Version>` in the `.csproj`.
5. **Push the tag** — so the version is recorded and CI can build from it.

> **Note:** if no tag exists yet, the release script errors and asks you to create one (or pass an explicit version, e.g. `./scripts/release-version.sh 0.1.87`).
