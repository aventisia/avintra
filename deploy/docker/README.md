# Docker deployment of Aventisia's servers

Aventisia's own servers can run from the images in this folder instead of the Jenkins bare-metal deploy. UAT (`avuat.aventisia.com`) goes first; production server 2 follows once UAT has run well on it. Production server 1 stays on Jenkins. Customers self-host with the same `compose.yml` by following `SELF-HOSTING.md`. Docker Hub setup and the original server 2 procedure are in the internal guide `dev-docs-v2/step-by-step/docker-hub-setup-and-deployment.md`.

## Files

| File | Purpose |
| --- | --- |
| `web.Dockerfile`, `docs.Dockerfile`, `nginx/` | Web app and docs images (`build-docker-images` skill) |
| `DEPLOYMENT.md` | Quick step-by-step guide to deploy the stack on one of Aventisia's servers |
| `SELF-HOSTING.md` | Step-by-step guide for customers who self-host: settings, host nginx and HTTPS, first sign-in, upgrades, backups, troubleshooting |
| `compose.yml` | One server's stack: every service bound to `127.0.0.1` except LiveKit's media ports; an optional bundled Postgres (profile `db`, see `DEPLOYMENT.md`); no docs site or Global Admin, so customer installs use it alone |
| `compose.aventisia.yml` | Aventisia's servers only: adds the docs site and the Global Admin app and API on top of `compose.yml`, turned on by `COMPOSE_FILE=compose.yml:compose.aventisia.yml` in `.env` |
| `deploy.sh` | Deploys one commit (full SHA) or release (version, e.g. `0.3.0`): refuses while a setting is `CHANGE_ME`, generates the `GENERATE_ON_FIRST_DEPLOY` secrets on a server's first deploy, pulls its images, fills the shared folders, starts the bundled Postgres when enabled, migrates Corsair, restarts, checks every service, seeds the Corsair tools |
| `.env.example` | Template for `/opt/avintra/.env`, the stack's only settings file |

## Flow

1. Every push to `uat` or `main` runs `.github/workflows/docker-images.yml`, which pushes all 8 images to the `aventisia` Docker Hub namespace (`api-…` and `app-…` tags in the private `avintra-global-admin` repo).
   - `uat` builds the web apps in staging mode and tags `uat-sha-<7-char commit>`.
   - `main` builds production and tags `sha-<7-char commit>`.
2. The deploy job runs `ssh deploy@<host> <sha>`; the key's forced command is `/opt/avintra/deploy.sh`.
   - `uat` deploys UAT right away (GitHub environment `uat`).
   - `main` deploys server 2 only while the repository variable `SERVER2_DOCKER_DEPLOY` is `true`, after a reviewer approves the `production-server2` environment once Jenkins has deployed the same commit to server 1.
3. `deploy.sh` builds the tag from `AVINTRA_TAG_PREFIX` in `.env` and records it only after every service answers. If anything fails after the shared folders change, it restores the previous release (the compose files and the tag still in `.env`). Corsair migrations stay applied.

Jenkins skips the services Docker runs on branches listed in `dockerDeployedBranches()` (today `uat`). It still uploads the Runner App zip into the shared folder.

## GitHub setup

| Where | Name | Value |
| --- | --- | --- |
| Repository variable | `DOCKERHUB_USERNAME` | Account that pushes to `aventisia` |
| Repository secret | `DOCKERHUB_TOKEN` | Its read-write access token |
| Repository variable | `SERVER2_DOCKER_DEPLOY` | `true` once server 2 runs Docker; unset until then |
| Environments `uat` and `production-server2` | Secrets `DEPLOY_SSH_KEY`, `DEPLOY_KNOWN_HOSTS`; variable `DEPLOY_HOST` | That server's deploy key, its `ssh-keyscan` line, its host name |

Limit `uat` to the `uat` branch and `production-server2` to `main` with required reviewers.

## Server layout

| Path | Contents |
| --- | --- |
| `/opt/avintra/deploy.sh` | Owned by root, so the `deploy` user cannot change it |
| `/opt/avintra/.env` | Every setting, from `.env.example`; mode 600, owned by `deploy`, never committed. Compose reads it for the `${...}` values, and it is the `env_file` of the .NET services and LLM Pipeline; Corsair receives only the settings `compose.yml` names. UAT sets `AVINTRA_TAG_PREFIX=uat-` |
| `/opt/avintra/compose.yml`, `compose.aventisia.yml`, `deploy.log` | The running release and the deploy history, written by `deploy.sh` |
| `/var/www/aventisia.com/files` | Shared folder (`AVINTRA_FILES_ROOT` in `.env`; customer installs use `/var/www/avintra`); `deploy.sh` replaces `skills/`, `configs/Corsair/` and `scripts/` from the images |

## Install or update `deploy.sh`

`deploy.sh` warns when the commit it deploys carries a different `deploy.sh`. Reinstall it from the server's branch (`uat` or `main`), reading it first:

```sh
curl -fsSL https://raw.githubusercontent.com/aventisia/avintra/uat/deploy/docker/deploy.sh -o /tmp/deploy.sh
less /tmp/deploy.sh
sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh
```

## Host nginx and firewall

The host's nginx terminates TLS and proxies to the `127.0.0.1` ports in `compose.yml` and `compose.aventisia.yml`: the APIs keep their bare-metal ports, and the static sites move to the frontend (8080), docs (8081) and Global Admin app (8082) containers. It also needs the LiveKit signaling route, the same as the edge image's `/livekit/` block but pointing at `http://127.0.0.1:7880/`, with WebSocket upgrade and 24-hour read and send timeouts. It must not proxy `/corsair/api/`: Corsair has no authentication of its own. Allow 7881/tcp and 7882/udp in the cloud firewall for LiveKit media.

## Switch a server from bare metal

Bare metal stays installed but stopped, so going back takes a minute.

1. Install Docker, create the `deploy` user and its forced-command key, log in to Docker Hub as that user, fill `/opt/avintra/.env`, install `deploy.sh`, and open the firewall ports.
2. Stop and disable the bare-metal units: `accounts_apis`, `workspace_apis`, `globaladmin_apis`, `llmpipeline_apis` and `corsair_apis`. Remove any standalone `livekit` container. The server is down from here until step 4 finishes.
3. Back up the host nginx site, change it as in [Host nginx and firewall](#host-nginx-and-firewall), and run `sudo nginx -t && sudo systemctl reload nginx`.
4. UAT: merge the change that lists `uat` in `dockerDeployedBranches()`; Jenkins stops deploying the services, and the workflow builds `uat-` images and deploys them. Server 2: set `SERVER2_DOCKER_DEPLOY` to `true` (Jenkins deploys only server 1, so it needs no switch). Either way, a commit whose images already exist deploys by hand with `sudo -H -u deploy /opt/avintra/deploy.sh <full sha>`.
5. Test sign-in, Workspace, a flow run, a voice call, a Corsair integration, the Runner download and Global Admin.

To go back: `docker compose down` in `/opt/avintra`, `sudo systemctl enable --now` the units, restore the nginx backup and reload it, and turn the deploy off (remove `uat` from `dockerDeployedBranches()`, or unset `SERVER2_DOCKER_DEPLOY`). On UAT, then run a manual Jenkins build with every component in `REPOS_TO_BUILD`, since bare metal missed the deploys made while Docker ran.

## Combine the settings into `.env` (one time)

Every setting now lives in `/opt/avintra/.env`; the `env/*.env` files are no longer read. On a server set up before that change, combine them before deploying a commit that has it (`deploy.sh` stops with "missing from .env" until you do):

```sh
cd /opt/avintra
sudo -u deploy sh -c 'cat .env env/*.env | grep -E "^[A-Z0-9_]+=." | sort -u > .env.merged && chmod 600 .env.merged'
sudo -u deploy cut -d= -f1 .env.merged | uniq -d   # must print nothing; a name here has different values in two files
sudo -u deploy sh -c 'mv .env .env.before-merge && mv .env.merged .env'
```

If the check prints a name, keep the correct line in `.env.merged`, delete the other, and run the last line. Settings with an empty value are dropped, which leaves them unset, the same thing. Then make sure `.env` has `COMPOSE_FILE=compose.yml:compose.aventisia.yml` and `AVINTRA_FILES_ROOT=/var/www/aventisia.com`.

Keep `env/` until the next deploy succeeds: a rollback to the previous release still reads it. Then delete `env/` and `.env.before-merge`.

## Day to day

Run from `/opt/avintra`:

| Task | Command |
| --- | --- |
| What is running | `grep AVINTRA_TAG .env`, `docker compose ps`, `tail deploy.log` |
| Roll back | `sudo -H -u deploy ./deploy.sh <previous SHA or version from deploy.log>` |
| Logs | `docker compose logs -f --tail=200 <service>`; .NET daily files are in `logs/<service>/` |
| Change an env var | Edit `.env`, then `docker compose up -d` (`restart` does not reread it) |

Each successful deploy removes images older than 30 days that no container uses, so rolling back further re-pulls them.
