# Docker deployment: quick guide

Deploy the Avintra stack (web apps, docs site, Accounts, Workspace, Global Admin, LLM Pipeline, Corsair, LiveKit) on one Linux server from the Docker Hub images. This guide is for Aventisia's servers; customers who self-host follow [SELF-HOSTING.md](SELF-HOSTING.md).

## You need

- Ubuntu server, a DNS name for it, and a TLS certificate (host nginx terminates TLS).
- PostgreSQL: either the bundled container (nothing to install) or an existing server the containers can reach.
- An Azure Blob connection string, OpenAI and OpenRouter keys, and a LiveKit key pair.
- A Docker Hub account with read access to the `aventisia` namespace (Global Admin images are private).

## 1. Install Docker

Install `docker-ce` and the compose plugin from [Docker's apt repo](https://docs.docker.com/engine/install/ubuntu/), then enable log rotation:

```sh
sudo tee /etc/docker/daemon.json <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "50m", "max-file": "5" }, "live-restore": true }
EOF
sudo systemctl restart docker
```

## 2. Deploy user and folders

```sh
sudo adduser --disabled-password --gecos "" deploy
sudo usermod -aG docker deploy
sudo install -d -o deploy -g deploy -m 750 /opt/avintra /opt/avintra/env /opt/avintra/logs
sudo mkdir -p /var/www/aventisia.com/files /var/www/aventisia.com/temp-files   # AVINTRA_FILES_ROOT in .env
sudo -H -u deploy docker login -u aventisia
```

## 3. Install `deploy.sh`

Read it first, then install it root-owned so the `deploy` user cannot change it. Use `main` instead of `uat` on a production server.

```sh
curl -fsSL https://raw.githubusercontent.com/aventisia/avintra/uat/deploy/docker/deploy.sh -o /tmp/deploy.sh
less /tmp/deploy.sh
sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh
```

## 4. Configure

Fetch the templates (UAT shown; `main` for production) and fill every `CHANGE_ME`:

```sh
B=https://raw.githubusercontent.com/aventisia/avintra/uat/deploy/docker
sudo -u deploy curl -fsSL -o /opt/avintra/.env $B/.env.example
for f in shared accounts-workspace global-admin-api llmpipeline-api corsair-api; do
  sudo -u deploy curl -fsSL -o /opt/avintra/env/$f.env $B/env/$f.env.example
done
sudo chmod 600 /opt/avintra/.env /opt/avintra/env/*.env
```

| File | Set |
| --- | --- |
| `/opt/avintra/.env` | `AVINTRA_FILES_ROOT=/var/www/aventisia.com` (Jenkins and the Runner uploads use that path), `AVINTRA_TAG_PREFIX=uat-` on UAT (empty on production), `COMPOSE_FILE=compose.yml:compose.aventisia.yml` (adds the docs site and Global Admin), `LIVEKIT_WS_URL=wss://<host>/livekit`, and the database choice below |
| `env/shared.env` | `APP_BASE_URL` (host name, no `https://`), `POSTGRESQL_*` |
| `env/accounts-workspace.env` | `ON_PREM_ADMIN_EMAIL`, the Blob connection string; read by both Accounts and Workspace |
| `env/llmpipeline-api.env` | The AI provider keys and the Qdrant URL and key the server uses today |
| `env/global-admin-api.env` | Nothing required, but the file must exist when `COMPOSE_FILE` includes `compose.aventisia.yml` |

**Database: pick one.**

| | Bundled Postgres (new server, Community, dev/UAT) | Existing Postgres |
| --- | --- | --- |
| `/opt/avintra/.env` | `COMPOSE_PROFILES=db` and `POSTGRESQL_USERNAME`; `deploy.sh` generates the password into both files | Leave `db` out |
| `env/shared.env` | `POSTGRESQL_HOST=postgres`, and the same username and password | The server's IP or host name (never `localhost`/`127.x`: inside a container that is the container itself), port, username, password |
| Data | Docker volume `avintra_pgdata`; it survives redeploys and there is no backup unless you add one | Yours |

The bundled image is `pgvector/pgvector:pg16` (Workspace needs the `vector` extension). The apps and Corsair create their databases on first start. An existing server needs `listen_addresses` and a `pg_hba.conf` line for the Docker networks (`172.16.0.0/12`); see Step 15 of the long guide. Switching an existing server to the bundled database starts it empty, so move the data first.

Commercial/Enterprise: also set `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` (same pair in `accounts-workspace.env` and `llmpipeline-api.env`).

**Secrets.** `JWT_SECRET_KEY`, the AES pair, `CORSAIR_KEK`, the bundled database password and the LiveKit key pair start as `GENERATE_ON_FIRST_DEPLOY`. On a server that has never deployed, `deploy.sh` fills them with random values (the same value wherever two files share a key) and prints which ones it set; back up `.env` and `env/` straight away. It never replaces a real value, and once `deploy.log` exists it refuses to generate.

**A server switching from bare metal, or any server whose database already has data, must not use generated secrets.** Before its first deploy, replace every `GENERATE_ON_FIRST_DEPLOY` with the value the bare-metal units use today (`/etc/environment`, the units, and `/home/admin/corsair/.env.local` for `CORSAIR_KEK`); new values make the existing data unreadable.

Quote values that contain `$` with single quotes. Never commit these files.

## 5. nginx and firewall

Point the host nginx at the `127.0.0.1` ports in [`compose.yml`](compose.yml): web apps 8080, Accounts 4000, Workspace 4001, LLM Pipeline 4003, LiveKit `/livekit/` 7880 (WebSocket upgrade), and from [`compose.aventisia.yml`](compose.aventisia.yml) docs 8081, Global Admin 8082 and Global Admin API 4004. Do not proxy Corsair. Details: [Host nginx and firewall](README.md#host-nginx-and-firewall). Reload with `sudo nginx -t && sudo systemctl reload nginx`.

Open 80, 443, 7881/tcp and 7882/udp. Docker-published ports bypass UFW, which is why `compose.yml` binds everything else to `127.0.0.1`.

## 6. First deploy

Images exist for every commit pushed to `uat` or `main` (CI: `.github/workflows/docker-images.yml`), and every release tag `vX.Y.Z` on `main`. Deploy a commit by its full SHA, or (production only, `AVINTRA_TAG_PREFIX` empty) a release by its version:

```sh
sudo -H -u deploy /opt/avintra/deploy.sh <40-char commit sha>
sudo -H -u deploy /opt/avintra/deploy.sh <version, e.g. 1.4.0>
```

The script pulls the images, starts the bundled Postgres if enabled, migrates Corsair, starts the stack, waits for every service, seeds the Corsair tools, and rolls back by itself if one does not answer. The databases are created and migrated on first start.

## 7. Check

```sh
cd /opt/avintra
docker compose ps
tail deploy.log
curl -I https://<host>/accounts/
```

Then sign in, send a chat message, upload a file to a knowledge base, and open the docs site and Global Admin.

## Day to day

| Task | Command (in `/opt/avintra`) |
| --- | --- |
| Redeploy or roll back | `sudo -H -u deploy ./deploy.sh <sha or version>` (previous ones are in `deploy.log`) |
| Logs | `docker compose logs -f --tail=200 <service>` |
| Change an env var | Edit `env/<file>.env`, then `docker compose up -d <service>` (`restart` does not reread env files) |
| Automatic deploys on push | GitHub environment secrets and an SSH forced-command key: [README, GitHub setup](README.md#github-setup) |
