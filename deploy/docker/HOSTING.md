# Host Avintra on Aventisia's servers

Set up an Aventisia server to run Avintra (Commercial edition, plus docs and Global Admin) from the Docker Hub images. Customers use [SELF-HOSTING.md](SELF-HOSTING.md).

Run commands on the server unless noted. Commands use production host names; on UAT use the UAT ones.

## Servers and hosts

| Server               | Branch | Deployed by                                                 |
| -------------------- | ------ | ----------------------------------------------------------- |
| `avuat`              | `uat`  | GitHub Actions, on every push to `uat`                      |
| `avweb01`, `avweb02` | `main` | **Deploy production** workflow, run by hand for each server |

| Host         | UAT                             | Production                  | Serves                                                          |
| ------------ | ------------------------------- | --------------------------- | --------------------------------------------------------------- |
| App          | `uat-avintra.aventisia.com`     | `avintra.aventisia.com`     | Accounts, Workspace, Studio, their APIs, voice calls, downloads |
| Global Admin | `uat-globaladmin.aventisia.com` | `globaladmin.aventisia.com` | Global Admin app, API at `/api`                                 |
| Docs         | `uat-docs.aventisia.com`        | `docs.aventisia.com`        | Docs site                                                       |

- Containers: `compose.yml` (apps, APIs, Corsair, LiveKit) and `compose.aventisia.yml` (docs, Global Admin).
- nginx on the server handles HTTPS. Shared folder: `/var/www/aventisia.com`. Uploads: Aventisia's Azure Storage.
- Deploys never touch the Runner App and desktop app downloads in `files/binaries/`; their publish scripts upload them.

## Requirements

- Ubuntu 22.04+ (x86-64), `sudo`, 2 vCPU, 8 GB RAM, 100 GB SSD. A server that also runs the code sandbox for 10 to 15 people needs more; see "Size the server".
- DNS for the three hosts pointing at the server or its load balancer, and the load balancer's source address.
- Aventisia's certificate (full chain and key) covering the three hosts, and `aventisia.com` if the server hosts the marketing site.
- Cloud firewall open: 22, 80, 443, 7881/tcp, 7882/udp.
- Docker Hub `aventisia` read token; GitHub admin on `aventisia/avintra`.
- Values for `.env`: Azure Storage, AI keys, Qdrant, SMTP, OAuth apps, Razorpay, Commercial tenant ID and instance key.

## Install

### Step 1: Docker

Install Docker Engine and the Compose plugin from [Docker's Ubuntu guide](https://docs.docker.com/engine/install/ubuntu/) (not Ubuntu's `docker.io`). Then:

```sh
sudo systemctl enable --now docker
sudo tee /etc/docker/daemon.json <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "50m", "max-file": "5" }, "live-restore": true }
EOF
sudo systemctl restart docker
sudo docker run --rm hello-world   # "Hello from Docker!"
```

### Step 2: User, folders, Docker Hub login

The `admin` user (with the publishers' SSH keys) must exist: the publish scripts upload as `admin`.

```sh
sudo adduser --disabled-password --gecos "" deploy
sudo usermod -aG docker deploy
sudo install -d -o deploy -g deploy -m 750 /opt/avintra /opt/avintra/logs
sudo install -d -o admin -g www-data -m 2775 /var/www/aventisia.com/files /var/www/aventisia.com/files/binaries /var/www/aventisia.com/files/scripts
sudo mkdir -p /var/www/aventisia.com/temp-files
sudo -H -u deploy docker login -u aventisia   # password: the read token
```

New server: copy `/var/www/aventisia.com/files/binaries/` from another server of the same branch.

### Step 3: Deploy script and settings

```sh
BRANCH=main   # uat on UAT
B=https://raw.githubusercontent.com/aventisia/avintra/$BRANCH/deploy/docker
curl -fsSL -o /tmp/deploy.sh $B/deploy.sh
curl -fsSL -o /tmp/avintra.env $B/.env.example
sudo test -e /opt/avintra/.env && echo "KEEPING the existing /opt/avintra/.env" \
  || sudo install -o deploy -g deploy -m 600 /tmp/avintra.env /opt/avintra/.env
sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh
```

### Step 4: Fill in `.env`

`sudo -u deploy nano /opt/avintra/.env`. Single-quote values containing `$`. Never commit it.

| Setting                                | UAT                                               | Production                            |
| -------------------------------------- | ------------------------------------------------- | ------------------------------------- |
| `APP_BASE_URL`                         | `uat-avintra.aventisia.com`                       | `avintra.aventisia.com`               |
| `LIVEKIT_WS_URL`                       | `wss://uat-avintra.aventisia.com/livekit`         | `wss://avintra.aventisia.com/livekit` |
| `ON_PREM_ADMIN_EMAIL`                  | Platform admin email (existing DB: today's value) | Same                                  |
| `AZURE_BLOB_STORAGE_CONNECTION_STRING` | UAT storage                                       | Production storage                    |
| `COMPOSE_FILE`                         | `compose.yml:compose.aventisia.yml`               | Same                                  |
| `AVINTRA_FILES_ROOT`                   | `/var/www/aventisia.com`                          | Same                                  |
| `AVINTRA_TAG_PREFIX`                   | `uat-`                                            | Empty                                 |
| `EXTRA_CORS_ORIGINS`                   | `https://uat-globaladmin.aventisia.com`           | `https://globaladmin.aventisia.com`   |
| `ON_PREM_TENANT_ID`                    | Global Admin → **On-prem Tenants**                | Same                                  |
| `ON_PREM_INSTANCE_KEY`                 | This server's instance key                        | Production instance key               |

The storage account also holds the original of every file a person attaches in chat (so the code sandbox can open it) until the chat or file is deleted; size it with that in mind.

Also uncomment and set:

- **Razorpay:** `RAZORPAY_ENABLED=true` plus `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` (test keys on UAT, live on production).
- **AI, email, sign-in:** `OPENAI_API_KEY`, `OPENROUTER_API_KEY`, other provider keys, `QDRANT_URL`, `QDRANT_API_KEY`, `SMTP_*`, `GOOGLE_OAUTH_*`, `GITHUB_OAUTH_*`, `MICROSOFT_SSO_*` (redirect URL `https://<app host>/accounts/sso-redirect`).
- **Voice telephony** (optional): tenant Twilio settings are entered in Workspace. The template's `VOICE_*` lines override the Twilio callback URLs, the worker token lifetime, and the hourly widget and phone call limits; leave them commented to use the defaults.
- **Database**, one of:
  - Container (no data to keep): keep the template's `COMPOSE_PROFILES=db` and `POSTGRESQL_HOST=postgres`.
  - PostgreSQL installed on this server: see **PostgreSQL installed on this server** below.
  - PostgreSQL on another server: see **PostgreSQL on another server** below.
- **Optional services (`COMPOSE_PROFILES`)**: a comma-separated list, with no spaces, of the optional service groups Docker Compose starts on this server: `db` (bundled PostgreSQL), `sandbox` (code sandbox) and `sandbox-egress` (PyPI access for it; it also needs the firewall unit in "Allow package installs", or the deploy stops). A group runs only when its name is in the list, so to add one, append its name to the existing value (`db` becomes `db,sandbox`; empty becomes `sandbox`), and to remove one, delete its name. Empty means none. The deploy applies the list; it does not change it.
- **Secrets** (`JWT_SECRET_KEY`, `AES_*`, `CORSAIR_KEK`, `LIVEKIT_API_*`, `POSTGRESQL_PASSWORD`):
  - Empty database: leave `GENERATE_ON_FIRST_DEPLOY`.

> Once .env is filled. It is good idea to back it up.

**PostgreSQL installed on this server.** Containers can't use `localhost` or the server's name (inside a container both mean the container itself), so they connect to the server's private IP:

```sh
ip -4 addr show scope global | grep inet                    # the server's private IP
sudo -u postgres psql -tc 'SHOW config_file' -c 'SHOW hba_file'   # where the two files below are
```

1. `.env`: empty `COMPOSE_PROFILES`, `POSTGRESQL_HOST=<private IP>`, and the port, username and password the server uses today.
2. `postgresql.conf`: `listen_addresses = 'localhost,<private IP>'`.
3. `pg_hba.conf`: add `host all <POSTGRESQL_USERNAME> 172.16.0.0/12 scram-sha-256` (`md5` if the existing lines use it).
4. Restart PostgreSQL, let only the containers reach it, and check:

```sh
sudo systemctl restart postgresql
sudo ufw allow from 172.16.0.0/12 to any port 5432 proto tcp
docker run --rm postgres:16-alpine pg_isready -h <private IP> -p 5432   # "accepting connections"
```

Keep 5432 closed in the cloud firewall. The database needs pgvector and a user that can create databases.

**PostgreSQL on another server.** Docker sends the containers' traffic out from this server's own address, so the database server sees this server's IP, never a `172.…` one. That is its private IP when both servers share a private network, otherwise its public IP.

1. `.env`: empty `COMPOSE_PROFILES`, `POSTGRESQL_HOST=<database server's IP>` (its private IP when the servers share a private network) or a host name that DNS resolves (containers do not read this server's `/etc/hosts`), and its port, username and password.
2. Its `postgresql.conf`: `listen_addresses = 'localhost,<its IP>'`, with an IP that `ip -4 addr` shows on the database server (a cloud server often shows only its private IP, even when you connect to its public one).
3. Its `pg_hba.conf`: add `host all <POSTGRESQL_USERNAME> <this server's IP>/32 scram-sha-256` for every server that runs the stack (`md5` if the existing lines use it), then restart PostgreSQL (a reload does not apply `listen_addresses`).
4. Its firewall, and the cloud firewall: open 5432 only to the servers that run the stack.
5. Check from each of those servers:

```sh
docker run --rm postgres:16-alpine pg_isready -h <POSTGRESQL_HOST> -p 5432   # "accepting connections"
```

Use the private IP whenever the servers share a private network. Over a public IP, also encrypt the connection: turn on SSL in PostgreSQL (`ssl = on` with a certificate), write `hostssl` instead of `host` in step 3 so unencrypted logins are refused, and set `POSTGRESQL_SSL_MODE=require` in `.env`. Use `verify-full` instead when the certificate comes from a public CA and names `POSTGRESQL_HOST`; it also checks the certificate. The database needs pgvector and a user that can create databases.

### Step 5: nginx and HTTPS

**Install nginx.org's stable package** (needs 1.25.1+, Ubuntu's is older). If Ubuntu's nginx is installed, remove it first:

```sh
sudo cp -a /etc/nginx /etc/nginx.ubuntu-package
sudo apt-get purge -y nginx nginx-common && sudo apt-get autoremove --purge -y
```

Install from [nginx.org's Ubuntu guide](https://nginx.org/en/linux_packages.html#Ubuntu), then:

```sh
sudo systemctl enable --now nginx
nginx -v   # 1.25.1 or newer
sudo rm -f /etc/nginx/conf.d/default.conf
sudo install -d -m 755 /etc/nginx/snippets /etc/nginx/aventisia-apps.d
sudo install -d -m 755 /etc/ssl/avplatform
sudo install -m 644 ssl-bundle.crt /etc/ssl/avplatform/ssl-bundle.crt
sudo install -m 600 ssl.key /etc/ssl/avplatform/ssl.key
```

**`/etc/nginx/nginx.conf`**:

```nginx
## NOTE: Replace LOAD_BALANCER_ADDRESS with the load balancer's source address.

user www-data;
worker_processes auto;
worker_rlimit_nofile 65535;
pid /run/nginx.pid;
error_log /var/log/nginx/error.log warn;

events {
    worker_connections 4096;
}

http {
    include /etc/nginx/mime.types;
    default_type application/octet-stream;
    sendfile on;
    tcp_nopush on;
    tcp_nodelay on;
    types_hash_max_size 2048;
    keepalive_timeout 65;
    client_header_timeout 12s;
    client_body_timeout 12s;
    server_tokens off;

    ssl_certificate     /etc/ssl/avplatform/ssl-bundle.crt;
    ssl_certificate_key /etc/ssl/avplatform/ssl.key;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-AES256-GCM-SHA384:ECDHE-RSA-AES256-GCM-SHA384:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305;
    ssl_prefer_server_ciphers off;
    ssl_session_cache shared:SSL:10m;
    ssl_session_timeout 1d;
    ssl_session_tickets off;

    set_real_ip_from LOAD_BALANCER_ADDRESS;
    real_ip_header X-Forwarded-For;
    real_ip_recursive on;

    map $http_upgrade $connection_upgrade {
        default upgrade;
        ''      close;
    }

    log_format main '$remote_addr - $remote_user [$time_local] "$request" $status $body_bytes_sent '
                    '"$http_referer" "$http_user_agent" "$http_x_forwarded_for" '
                    'rt=$request_time uct="$upstream_connect_time" uht="$upstream_header_time" urt="$upstream_response_time"';
    access_log /var/log/nginx/access.log main buffer=32k flush=5s;

    gzip on;
    gzip_vary on;
    gzip_proxied any;
    gzip_comp_level 6;
    gzip_min_length 1000;
    gzip_types text/plain text/css text/javascript text/xml application/javascript application/json application/xml application/xml+rss application/wasm image/svg+xml;

    include /etc/nginx/conf.d/*.conf;
    include /etc/nginx/sites-enabled/*;
}
```

**`/etc/nginx/snippets/avintra-proxy.conf`**:

```nginx
proxy_http_version 1.1;
proxy_set_header Host $host;
# IMPORTANT NOTE: the APIs read the first X-Forwarded-For entry, so pass only the address nginx trusts.
proxy_set_header X-Real-IP $remote_addr;
proxy_set_header X-Forwarded-For $remote_addr;
proxy_set_header X-Forwarded-Proto $scheme;
proxy_set_header X-Forwarded-Host $host;
proxy_set_header X-Forwarded-Port $server_port;
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection $connection_upgrade;

proxy_connect_timeout 10s;
proxy_send_timeout 600s;
proxy_read_timeout 600s;
send_timeout 300s;

proxy_buffer_size 128k;
proxy_buffers 8 256k;
proxy_busy_buffers_size 256k;

client_max_body_size 100M;
client_body_buffer_size 128k;
```

**`/etc/nginx/snippets/avintra-headers.conf`**:

```nginx
add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
add_header X-Content-Type-Options "nosniff" always;
add_header X-Frame-Options "DENY" always;
add_header Referrer-Policy "strict-origin-when-cross-origin" always;
add_header Permissions-Policy "camera=(), microphone=(self), geolocation=(), fullscreen=(self), payment=(), usb=()" always;
add_header X-Served-By $hostname always;
add_header Content-Security-Policy "default-src 'self'; script-src 'self' https://checkout.razorpay.com; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; img-src 'self' data: blob:; media-src 'self' data: blob: https://avplatformstorage.blob.core.windows.net; font-src 'self' https://fonts.gstatic.com data:; object-src 'none'; frame-ancestors 'self' https://aventisia.com; base-uri 'self'; frame-src 'self' https://api.razorpay.com; connect-src 'self' blob: https://*.aventisia.com https://lumberjack.razorpay.com $avintra_csp_desktop;" always;
```

`/etc/nginx/conf.d/avintra.conf`:

```nginx
# NOTE: (on UAT, use the UAT host names)
map $http_user_agent $avintra_csp_desktop {
    ~^AvintraDesktopApp "http://ipc.localhost ws://127.0.0.1:*;";
    default "";
}

server {
    listen 80;
    listen [::]:80;
    server_name avintra.aventisia.com globaladmin.aventisia.com docs.aventisia.com;
    return 301 https://$host$request_uri;
}

# App host. default_server so a load balancer health check without a host name reaches /health.
server {
    listen 443 ssl default_server;
    listen [::]:443 ssl default_server;
    http2 on;
    server_name avintra.aventisia.com;

    include /etc/nginx/snippets/avintra-headers.conf;
    include /etc/nginx/snippets/avintra-proxy.conf;

    location /health {
        access_log off;
        default_type text/plain;
        return 200 "OK\n";
    }

    location = / { return 301 /accounts/; }

    # Responses with tokens, credentials or API keys are never compressed.
    location ~ ^/accounts/api/(auth|me|sa/platform-vault-credential) {
        gzip off;
        rewrite ^/accounts/api/(.*)$ /api/$1 break;
        proxy_pass http://127.0.0.1:4000;
    }
    location /accounts/api/    { proxy_pass http://127.0.0.1:4000/api/; }
    location ~ ^/workspace/api/([a-z-]*vault-credential|api-keys|trigger/api-key) {
        gzip off;
        rewrite ^/workspace/api/(.*)$ /api/$1 break;
        proxy_pass http://127.0.0.1:4001;
    }
    location /workspace/api/   { proxy_pass http://127.0.0.1:4001/api/; }
    location /llmpipeline/api/ { proxy_pass http://127.0.0.1:4003/api/; }

    # Twilio Media Streams: one WebSocket per escalation leg, for the call's length.
    location /llmpipeline/api/v2/voice/telephony/ {
        proxy_pass http://127.0.0.1:4003/api/v2/voice/telephony/;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $remote_addr;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-Host $host;
        proxy_set_header X-Forwarded-Port $server_port;
        proxy_buffering off;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
    }

    location /livekit/ {
        proxy_pass http://127.0.0.1:7880/;
        proxy_buffering off;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
    }

    # Only downloads and the Runner install script are public.
    location /files/binaries/ { proxy_pass http://127.0.0.1:4000/api/binaries/; }
    location /files/scripts/  { proxy_pass http://127.0.0.1:4000/api/scripts/; }

    # The chat preview sends its own sandbox headers; its add_header keeps the host's off it.
    location = /workspace/chat-preview.html {
        proxy_pass http://127.0.0.1:8080;
        proxy_hide_header Strict-Transport-Security;
        add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    }

    # The voice widget is embedded in customer pages; the frontend container sends its
    # own widget headers, and this location's add_header keeps the host's frame policy off it.
    location = /workspace/voice-widget.html {
        proxy_pass http://127.0.0.1:8080;
        proxy_hide_header Strict-Transport-Security;
        add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    }

    location /accounts/  { proxy_pass http://127.0.0.1:8080; }
    location /workspace/ { proxy_pass http://127.0.0.1:8080; }
    location /studio/    { proxy_pass http://127.0.0.1:8080; }

    # Other aventisia apps on this host, such as CRM and Atlas etc
    include /etc/nginx/aventisia-apps.d/*.conf;

    location / { return 404; }
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name globaladmin.aventisia.com;

    include /etc/nginx/snippets/avintra-headers.conf;
    include /etc/nginx/snippets/avintra-proxy.conf;

    location /api/ { proxy_pass http://127.0.0.1:4004; }
    location /     { proxy_pass http://127.0.0.1:8082; }
}

server {
    listen 443 ssl;
    listen [::]:443 ssl;
    http2 on;
    server_name docs.aventisia.com;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Permissions-Policy "camera=(), microphone=(), geolocation=(), fullscreen=(self), payment=(), usb=()" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self' 'unsafe-inline' 'wasm-unsafe-eval' https://cdn.aventisia.com; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; img-src 'self' data:; font-src 'self' https://fonts.gstatic.com; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; connect-src 'self' https://*.aventisia.com;" always;

    include /etc/nginx/snippets/avintra-proxy.conf;

    location / { proxy_pass http://127.0.0.1:8081; }
}
```

```sh
sudo nginx -t && sudo systemctl reload nginx
```

Rules:

- A `location` with its own `add_header` or `proxy_set_header` loses **all** inherited ones; repeat the snippet inside it.
- Never route port 4006 (Corsair has no sign-in).
- Certificate renewal: replace the two files in `/etc/ssl/avplatform/` and reload.
- `X-Served-By` names the answering server for the two-server chat routing check below. On an existing server, add the `add_header X-Served-By $hostname always;` line to `/etc/nginx/snippets/avintra-headers.conf`, then run `sudo nginx -t && sudo systemctl reload nginx`.

### Step 6: Firewall

```sh
sudo ufw default deny incoming
sudo ufw default allow outgoing
sudo ufw allow 22/tcp   # keep open to all: GitHub Actions deploys over SSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 7881/tcp
sudo ufw allow 7882/udp
sudo ufw logging low
sudo ufw --force enable
sudo ufw status verbose
```

Behind a load balancer, once DNS points at it, allow web traffic only from it:

```sh
sudo ufw allow proto tcp from <load balancer address> to any port 80,443
sudo ufw delete allow 80/tcp
sudo ufw delete allow 443/tcp
```

### Step 7: Connect to GitHub Actions

Create the server's environment in GitHub (**Settings → Environments**):

| Environment    | Server  | Deployment branches | Required reviewers |
| -------------- | ------- | ------------------- | ------------------ |
| `uat`          | UAT     | Only `uat`          | None               |
| `prod-avweb01` | avweb01 | Only `main`         | Yes                |
| `prod-avweb02` | avweb02 | Only `main`         | Yes                |

On your machine:

```sh
SERVER=uat   # avweb01 or avweb02
ssh-keygen -t ed25519 -N '' -C github-actions-$SERVER -f avintra-$SERVER-deploy
```

On the server, with the contents of `avintra-<server>-deploy.pub`:

```sh
sudo install -d -o deploy -g deploy -m 700 /home/deploy/.ssh
echo 'restrict,command="/opt/avintra/deploy.sh" <contents of avintra-<server>-deploy.pub>' | sudo -u deploy tee -a /home/deploy/.ssh/authorized_keys
sudo chmod 600 /home/deploy/.ssh/authorized_keys
```

If `sshd_config` sets `AllowUsers` (or `AllowGroups`), add `deploy` to it, then `sudo sshd -t && sudo systemctl reload ssh`. Otherwise sshd refuses `deploy` before checking the key, and the workflow fails with "Permission denied (publickey,password)". Do not restrict `deploy` by source address: GitHub runner IPs change.

On your machine:

```sh
ENVIRONMENT=uat            # prod-avweb01 or prod-avweb02
HOST=avuat.aventisia.com   # host GitHub Actions connects to
gh secret set DEPLOY_SSH_KEY --env $ENVIRONMENT --repo aventisia/avintra < avintra-$SERVER-deploy \
  && ssh-keyscan -t ed25519 $HOST | gh secret set DEPLOY_KNOWN_HOSTS --env $ENVIRONMENT --repo aventisia/avintra \
  && gh variable set DEPLOY_HOST --env $ENVIRONMENT --repo aventisia/avintra --body $HOST \
  && rm avintra-$SERVER-deploy avintra-$SERVER-deploy.pub
```

Once per repository: variable `DOCKERHUB_USERNAME` and secret `DOCKERHUB_TOKEN` (read-write).

### Step 8: First deploy

```sh
SHA=$(git ls-remote https://github.com/aventisia/avintra refs/heads/main | cut -f1)   # refs/heads/uat on UAT
sudo -H -u deploy /opt/avintra/deploy.sh $SHA
```

A new server prints its generated secrets: **back up `/opt/avintra/.env` straight away.** If a service fails to start, the script stops and restores the previous release.

### Step 9: Check

```sh
cd /opt/avintra
docker compose ps
tail deploy.log
curl -s --connect-to ::127.0.0.1: https://avintra.aventisia.com/health                      # OK
curl -sI --connect-to ::127.0.0.1: https://avintra.aventisia.com/accounts/ | grep -iE '^HTTP|strict-transport|content-security'
curl -sI --connect-to ::127.0.0.1: https://avintra.aventisia.com/files/configs/ | head -1   # 404
curl -sI --connect-to ::127.0.0.1: https://globaladmin.aventisia.com/ | head -1
curl -sI --connect-to ::127.0.0.1: https://docs.aventisia.com/ | head -1
```

New database: get the first admin password with `docker compose logs accounts-api | grep -E 'Super user|Password:'`, then sign in and change it.

In the browser: sign in, open Workspace and Studio, chat with an agent, query a knowledge base, run a flow, start a voice call, connect an integration, download the Runner App, open docs, sign in to Global Admin.

## Deploy production

1. GitHub → **Actions → Deploy production → Run workflow** on `main`; pick `avweb01` or `avweb02`.
2. Target: a full `main` SHA or a version like `1.4.0`; empty deploys the latest `main`. A SHA deploy shows the newest release tag in the Workspace sidebar, which may be older than the code; only a version deploy shows its own version.
3. A reviewer of the environment approves.

Or: `gh workflow run deploy-production.yml --repo aventisia/avintra --ref main -f server=avweb01 -f target=<sha or version>`.

One server at a time. Roll back by running it again with an earlier SHA or version (see `deploy.log`). A failed deploy leaves the server on its previous release.

## Deploy by hand

In `/opt/avintra`:

| Task                    | Command                                                  |
| ----------------------- | -------------------------------------------------------- |
| Deploy a commit         | `sudo -H -u deploy ./deploy.sh <full sha>`               |
| Deploy a release (prod) | `sudo -H -u deploy ./deploy.sh <version>`                |
| Roll back               | `sudo -H -u deploy ./deploy.sh <earlier sha or version>` |

UAT deploys commits only. After each successful deploy the server keeps the images of the last 3 distinct targets in `deploy.log` (including the code sandbox image of the deployed release) and removes older Avintra images; images of other software and images a running container uses are never removed. A server with fewer than 3 entries in `deploy.log` before the deploy removes no image. Rolling back to one of those 3 releases downloads nothing; rolling back to an older release downloads its images again.

A deploy skips the Corsair tool seeding and each seed folder copy when the images they depend on have not changed since the last successful deploy, and says which steps it skipped. If a failed deploy started the seeding and rolled back, it clears that record, so the next deploy runs those steps again. To force every skipped step to run on the next deploy, delete the seed record as `deploy`:

```sh
sudo -H -u deploy rm -f /opt/avintra/.seed-state
```

A database restored from a backup or a seed folder edited by hand is not detected; delete the seed record to repair it.

## Keep the server's files up to date

**deploy.sh**, when a deploy warns that it differs:

```sh
BRANCH=main   # uat on UAT
curl -fsSL -o /tmp/deploy.sh https://raw.githubusercontent.com/aventisia/avintra/$BRANCH/deploy/docker/deploy.sh
less /tmp/deploy.sh
sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh
```

**.env**, when `.env.example` gains a setting: add it by hand before the change deploys. Never overwrite `.env` with the template (the secrets are lost). See what changed:

```sh
BRANCH=main   # uat on UAT
OLD=$(sudo tail -1 /opt/avintra/deploy.log | cut -d' ' -f2)
OLD_REF=$([[ $OLD =~ ^[0-9a-f]{40}$ ]] && echo $OLD || echo refs/tags/v${OLD#v})
diff <(curl -fsSL https://raw.githubusercontent.com/aventisia/avintra/$OLD_REF/deploy/docker/.env.example) \
     <(curl -fsSL https://raw.githubusercontent.com/aventisia/avintra/$BRANCH/deploy/docker/.env.example)
```

Apply with `docker compose up -d`.

## Slide previews

Home chat shows PowerPoint files as slide pictures on every edition. There is nothing to turn on: LibreOffice is in the LLM Pipeline image (about 400 MB more). Pictures stay in the `llmpipeline-api` container's temporary folder, up to 512 MB, and are deleted when it restarts. Each container converts two decks at a time; when it is busy or fails, the user sees "Preview not available right now" and can still download the file. `docker compose logs llmpipeline-api workspace-api` shows why.

## Code sandbox (optional)

Lets the chat assistant, chat agents with the Run Python action, and their signed-in browser voice calls run Python in a locked-down container per person (Commercial and Enterprise tenants; automations are below). It is off by default; with it off no service has the Docker socket. Try it on UAT first. Each person has one sandbox; how many exist and how much they run is limited ("Capacity and limits").

How it fits: `llmpipeline-api` calls `sandbox-api` over the internal `sandbox-control` network. In the default shared mode `sandbox-api` mounts the platform's `/var/run/docker.sock` and is the only service with that socket; it is root on this host, so treat its token (`SANDBOX_API_TOKEN`, generated by `deploy.sh`) like a root password. To narrow that Docker access, use a dedicated Docker service ("Dedicated Docker service") or a dedicated sandbox server ("Dedicated sandbox server"). Each sandbox is a gVisor (`runsc`) container with a read-only root, no capabilities, 1 GB memory, 1 CPU, 256 processes, and no network (or only the PyPI proxy, below). Sandboxes share the `avintra-sandbox.slice` memory cap, and its parent `avintra.slice` ranks them below the platform's containers for CPU, so they cannot starve the stack. Connector credentials never enter a sandbox.

### Install gVisor (once per server)

```sh
# Follow https://gvisor.dev/docs/user_guide/install/ to install runsc and containerd-shim-runsc-v1.
# Shared Docker service mode: register runsc with the platform Docker daemon.
sudo runsc install                 # adds the runsc runtime to /etc/docker/daemon.json
sudo nano /etc/docker/daemon.json  # keep your existing keys; make sure it also has "live-restore": true
sudo systemctl restart docker
docker run --rm --runtime=runsc hello-world

BRANCH=uat # for main branch set main
B=https://raw.githubusercontent.com/aventisia/avintra/$BRANCH/deploy/docker/sandbox   # BRANCH as in step 3
sudo curl -fsSL -o /etc/systemd/system/avintra.slice $B/avintra.slice
sudo curl -fsSL -o /etc/systemd/system/avintra-sandbox.slice $B/avintra-sandbox.slice
sudo systemctl daemon-reload
```

Run the last three commands again on a server whose sandbox was set up before `avintra.slice` existed, or after a release changes a slice; `daemon-reload` applies the new limits to running sandboxes.

`live-restore` keeps sandboxes running through a Docker restart; `sandbox-api` removes every leftover sandbox when it starts, so none outlives its service. With the dedicated Docker service, the platform daemon needs no `runsc`; the dedicated daemon has its own config (below).

### Turn it on

In `/opt/avintra/.env`: add `sandbox` to the `COMPOSE_PROFILES` list, comma-separated with what is already there (`db` becomes `db,sandbox`; an empty list becomes `sandbox`), set `SANDBOX_ENABLED=true`, and keep `SANDBOX_RUNTIME=runsc` (the service refuses any other runtime in production). Each person has one sandbox. When they run code in another of their chats it clears the working files of the previous chat (files already saved to a chat stay); while it is running code, the other chat's run is refused as busy. In production the service refuses the host, default bridge and container networks. Then deploy as usual. The deploy pulls the sandbox image, adds `DOCKER_GID` (the host's `docker` group) to `.env` once, and waits for `sandbox-api` to answer `/healthz`, which also proves `runsc` is registered.

The Aventisia hosts (`avuat`, `avweb01`, `avweb02`) have no sandbox until someone does this; nothing else changes without it.

For `pip install` inside the sandbox, also do "Allow package installs" below; adding `sandbox-egress` without its firewall unit stops the deploy.

### Capacity and limits

Set any of these in `/opt/avintra/.env` and deploy; unset means the default. On a dedicated sandbox server, pass them to the `sandbox-api` container with `-e` (below).

| Setting                           | Default | What it limits |
| --------------------------------- | ------- | -------------- |
| `SANDBOX_MAX_LIVE`                | 12      | Sandboxes that exist at once, one per person. |
| `SANDBOX_MAX_RUNNING`             | 4       | Sandboxes running code at the same moment. |
| `SANDBOX_QUEUE_WAIT_S`            | 15      | Seconds a run waits for a sandbox or a running slot before "busy" (0 to 30). |
| `SANDBOX_RUNS_PER_MINUTE`         | 10      | Runs per person per minute. |
| `SANDBOX_WORKSPACE_MAX_RUNNING`   | 3       | Runs at the same moment per workspace. |
| `SANDBOX_WORKSPACE_DAILY_SECONDS` | 14400   | Run time per workspace per day (wall-clock seconds, from midnight UTC). |
| `SANDBOX_MEMORY_RESERVE_MB`       | 1024    | Server memory kept free: a new sandbox needs its 1 GB cap free on top of this. |
| `SANDBOX_AUTOMATION_MAX_RUNNING`  | 2       | Code runs of automations at the same moment, apart from the chat limits above. |
| `SANDBOX_AUTOMATION_WORKSPACE_MAX_RUNNING` | 1 | Automation code runs at the same moment per workspace. |
| `SANDBOX_AUTOMATION_WORKSPACE_DAILY_SECONDS` | 14400 | Automation code run time per workspace per day, counted apart from chat's. |
| `SANDBOX_AUTOMATION_QUEUE_WAIT_S` | 120     | Seconds an automation's code run waits for a slot and memory before "The server was busy" (0 to 300). |

- A run waits, first come first served, when every running slot is taken or its workspace is at its limit; a workspace at its limit does not hold up the others. A person or workspace over the per-minute or daily limit is refused at once. The message names the limit. A person's own second run is refused as busy, not queued.
- When `SANDBOX_MAX_LIVE` sandboxes exist or free memory is short, the least recently used sandbox that has had no call for 90 seconds is removed to make room (one per waiting request when it is memory that is short). Its unsaved working files are lost, as with an idle removal.
- The wait applies to each step, so a person's first run can wait once for a sandbox and once more for a running slot.
- Run again counts like a chat run. Refused runs execute nothing and are not in Code audit.
- Code an automation runs on Avintra servers uses only the `SANDBOX_AUTOMATION_*` settings: every run gets a new sandbox with no network (whatever `SANDBOX_NETWORK` says), removed when the code ends, and chat and automations never take each other's slots or daily time. They share the server's memory: an automation run waits for free memory and never removes a chat's sandbox to get it. There is no per-minute limit. Each run holds up to 1 GB, so count `SANDBOX_AUTOMATION_MAX_RUNNING` more sandboxes when sizing.
- Each sandbox service counts on its own: two servers with their own sandboxes each apply these limits, and one dedicated sandbox server counts both servers together. Restarting `sandbox-api` resets the counts.
- A chat with "Keep my variables" on keeps its idle sandbox 10 minutes instead of 3, unless room is needed sooner.
- The memory check reads the machine `sandbox-api` runs on. With a `tcp://` `SANDBOX_DOCKER_HOST` that is the wrong machine, so the check is off.

### Size the server

The sizing is for a sandbox sharing a platform server. A dedicated sandbox server uses the same settings and can raise them to its own size.

**Not measured yet.** Measure on the target server before 10 to 15 people use it, then record the figures here and set `MemoryMax` in `avintra-sandbox.slice` and the settings above from them. The 2 GB cap was chosen for two sandboxes and may not hold 12: when the cap is full, the kernel stops processes inside it, which can end another person's run.

| Figure                                                     | Value                 |
| ---------------------------------------------------------- | --------------------- |
| Idle memory per sandbox (gVisor overhead included)         | not measured          |
| Peak memory per sandbox (working areas in RAM included)    | not measured          |
| Shared cap, `MemoryMax`                                    | 2 GB, not yet sized   |
| Wait for a person's first sandbox                          | not measured          |
| Server CPU and memory for 12 people                        | not measured          |

To measure, with the platform running normally on the server:

1. From a checkout of the deployed commit, install `httpx` and run `tests/sandbox/load_check.py` with `SANDBOX_TEST_URL=http://<sandbox-api container address>:4007` (from `docker inspect`) and `SANDBOX_TEST_TOKEN` (`SANDBOX_API_TOKEN` in `.env`); with the dedicated Docker service also `DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock`. Add `--probe https://<app host>/llmpipeline/api/health-check` to time an application under load. It starts 12 people in one workspace, each writing 64 MB to the working area and holding 256 MB.
2. It prints idle and peak memory per sandbox and of the slice, the lowest free memory of the server, swap growth, the longest waits and any refusals. Run it again with `--workspaces 4` to fill all four running slots. Keep the platform's pages open meanwhile.
3. Set `MemoryMax` above the slice's peak, with room for heavier scripts (one sandbox can use up to 1 GB, and the 256 MB `/workspace` and 128 MB `/tmp` count inside it). The server needs the platform's own memory in use, plus `MemoryMax`, plus `SANDBOX_MEMORY_RESERVE_MB`.
4. The first run's wait is also on the metrics page. If it is more than a few seconds, file an issue for a pool of ready sandboxes.

Swap never grows from sandboxes (`MemorySwapMax=0`); if the check shows the server swapping, raise the reserve or the server's memory.

### Metrics

`GET /metrics` on `sandbox-api` answers in Prometheus text format, with the same bearer token as its other calls: live and idle sandboxes, running and waiting runs, how long runs waited and how long a first sandbox took, refusals by limit, timeouts, out-of-memory stops and removals. It names no person or workspace. `sandbox-api` publishes no port, so read it from the server itself:

```sh
cd /opt/avintra
docker compose exec sandbox-api python -c "import os, urllib.request as u; print(u.urlopen(u.Request('http://127.0.0.1:4007/metrics', headers={'Authorization': 'Bearer ' + os.environ['SANDBOX_API_TOKEN']})).read().decode())"
```

With a dedicated sandbox server: `curl -H "Authorization: Bearer <token>" https://<sandbox host>/metrics` from a platform server.

### Dedicated Docker service (optional)

Run a second Docker daemon used only for sandboxes, so the Docker access `sandbox-api` holds reaches only sandbox containers: the platform `docker` command lists no sandbox containers, and a run cannot see or affect a platform container. Shared mode keeps working, and switching is safe because sandbox files are disposable (#885: a chat's saved files are copied back into its next sandbox).

1. Install gVisor (above), then install the dedicated daemon's unit and config:

```sh
BRANCH=main # uat on UAT
B=https://raw.githubusercontent.com/aventisia/avintra/$BRANCH/deploy/docker/sandbox
sudo install -d -m 755 /etc/avintra/sandbox
sudo curl -fsSL -o /etc/avintra/sandbox/daemon.json $B/daemon.json
sudo curl -fsSL -o /etc/systemd/system/avintra-sandbox-dockerd.service $B/avintra-sandbox-dockerd.service
sudo systemctl daemon-reload
sudo systemctl enable --now avintra-sandbox-dockerd
sudo env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock docker run --rm --runtime=runsc hello-world
```

The dedicated daemon listens on `/run/avintra-sandbox/docker.sock` (group `docker`), stores containers and images in `/var/lib/avintra-sandbox-docker`, uses bridge `docker-avsbx0` (`172.30.250.1/24`, created by the unit before the daemon starts) and address pool `172.31.0.0/16`, and registers `/usr/local/bin/runsc --platform=systrap`. It runs with `"iptables": false`, so it never rewrites the platform daemon's firewall and NAT rules; `sudo iptables -t nat -S DOCKER` prints the same rules before and after `sudo systemctl restart avintra-sandbox-dockerd`. When it runs the PyPI proxy, the `avintra-sandbox-firewall` unit ("Allow package installs") gives the proxy its route out. Deploy downloads updated copies of the unit and `daemon.json` to `/opt/avintra/sandbox/`; copy them to `/etc` when they change, then `sudo systemctl daemon-reload && sudo systemctl restart avintra-sandbox-dockerd` (`live-restore` keeps running sandboxes).

2. In `/opt/avintra/.env`, uncomment `SANDBOX_DOCKER_SOCKET=/run/avintra-sandbox/docker.sock` and keep `SANDBOX_DOCKER_HOST=unix:///var/run/docker.sock` (the path inside `sandbox-api`; compose mounts the selected socket there). If `sandbox-egress` is in `COMPOSE_PROFILES`, remove it: the deploy refuses it in dedicated mode and runs `avintra-sandbox-egress` on the sandbox daemon instead when `SANDBOX_PROXY_URL` is set.
3. Deploy. It checks the active unit, socket, daemon and `runsc` runtime, removes leftover sandboxes, `sandbox-egress` and `avintra-sandbox-net` from the platform daemon (disposable), pulls the sandbox image to the dedicated daemon, and keeps the last 3 image tags on both daemons. With `SANDBOX_PROXY_URL` set it creates `avintra-sandbox-net` on the dedicated daemon and runs `avintra-sandbox-egress` at `172.29.250.2` there.
4. Run the isolation checks with the dedicated boundary check on:

```sh
SANDBOX_TEST_DEDICATED_DOCKER=1 tests/sandbox/run-security-checks.sh
```

The script also turns it on when `/run/avintra-sandbox/docker.sock` exists. It checks that the platform daemon lists no `avintra.sandbox=1` container, that the dedicated daemon lists this run's sandbox and no platform container, and that `sandbox-api` mounts the dedicated socket.

### Dedicated sandbox server (optional)

One sandbox service can serve both `avweb01` and `avweb02`, so a sandbox run does not depend on which platform server answers chat and sandbox runs need no sticky routing. Chat tool approvals still live in one LLM Pipeline process, so "Check chat routing on two servers" still applies. The sandbox server must be reachable only by the LLM Pipeline servers, and only over TLS: in production the LLM Pipeline refuses to start, and `deploy.sh` stops the deploy, when `SANDBOX_API_URL` is `http://` to any host other than `localhost`, `127.0.0.1`, `[::1]` or the bundled `sandbox-api`, because every run's code and the sandbox token travel on that connection.

When a release changes the sandbox, update this server before the platform servers: an older sandbox service does not know a newer LLM Pipeline's requests (Run again would not get a cleared sandbox).

Prepare the sandbox server:

1. Follow steps 1–2 of this guide (Docker, `deploy` user and folders, Docker Hub login), install gVisor, and install the dedicated Docker service above.
2. Copy `SANDBOX_API_TOKEN`, `DOCKERHUB_NS` and the deployed image tag (`AVINTRA_TAG`) from a platform server's `/opt/avintra/.env`. Pull both images (the sandbox image goes to the dedicated daemon, `sandbox-api` to the platform daemon):

```sh
TAG=1.2.3   # AVINTRA_TAG on the platform servers
NS=aventisia
sudo -H -u deploy env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock docker pull $NS/avintra-sandbox:$TAG
sudo -H -u deploy docker pull $NS/avintra-sandbox-api:$TAG
sudo -H -u deploy docker pull ubuntu/squid:6.6-24.04_edge   # only with package installs below
```

3. Run `sandbox-api` on the platform daemon, publishing 4007 only on loopback, with the TLS reverse proxy below in front:

```sh
TOKEN=<SANDBOX_API_TOKEN>
sudo docker rm -f sandbox-api 2>/dev/null || true
sudo docker run -d --name sandbox-api --restart unless-stopped \
  --read-only --tmpfs /tmp --cap-drop ALL --security-opt no-new-privileges:true \
  --group-add "$(getent group docker | cut -d: -f3)" \
  -e ENV=production -e SANDBOX_API_TOKEN="$TOKEN" \
  -e SANDBOX_IMAGE="$NS/avintra-sandbox:$TAG" \
  -e SANDBOX_RUNTIME=runsc \
  -e SANDBOX_MAX_LIVE=12 -e SANDBOX_MAX_RUNNING=4 -e SANDBOX_QUEUE_WAIT_S=15 \
  -e SANDBOX_RUNS_PER_MINUTE=10 -e SANDBOX_WORKSPACE_MAX_RUNNING=3 \
  -e SANDBOX_WORKSPACE_DAILY_SECONDS=14400 -e SANDBOX_MEMORY_RESERVE_MB=1024 \
  -e SANDBOX_CGROUP_PARENT=avintra-sandbox.slice \
  -e SANDBOX_DOCKER_HOST=unix:///var/run/docker.sock \
  -v /run/avintra-sandbox/docker.sock:/var/run/docker.sock \
  -p 127.0.0.1:4007:4007 \
  "$NS/avintra-sandbox-api:$TAG"
```

Put nginx in front as the only way in. Get a certificate for `<sandbox host>` that the platform servers trust, then add `/etc/nginx/conf.d/avintra-sandbox.conf` (replace the host name, certificate paths and the two platform servers' public addresses):

```nginx
server {
    listen 443 ssl;
    http2 on;
    server_name <sandbox host>;

    ssl_certificate     /etc/letsencrypt/live/<sandbox host>/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/<sandbox host>/privkey.pem;
    ssl_protocols       TLSv1.2 TLSv1.3;

    allow <avweb01 address>;
    allow <avweb02 address>;
    deny  all;

    client_max_body_size 100m;
    proxy_read_timeout   180s;

    location / {
        proxy_pass         http://127.0.0.1:4007;
        proxy_http_version 1.1;
        proxy_set_header   Host $host;
        proxy_set_header   X-Forwarded-For $remote_addr;
        proxy_set_header   X-Forwarded-Proto https;
    }
}

server {
    listen 80;
    server_name <sandbox host>;
    return 301 https://$host$request_uri;
}
```

Run `sudo nginx -t && sudo systemctl reload nginx`, and allow only the platform servers to 443 in the cloud firewall (Docker-published ports bypass UFW, and 4007 stays on loopback). Check it from a platform server: `curl -fsS https://<sandbox host>/healthz` must succeed, and `curl -sS --max-time 5 http://<sandbox host>:4007/healthz` must fail. The bearer token must stay secret; a certificate error means the platform servers do not trust the certificate, so fix that rather than turning verification off.

4. Package installs (optional): copy `deploy/docker/sandbox/{squid.conf,allowlist.txt,iptables-sandbox.sh,avintra-sandbox-firewall.service}` to `/opt/avintra/sandbox/` on the sandbox server, install and start the firewall unit as in "Allow package installs", then prepare the proxy on the dedicated daemon:

```sh
sudo env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock docker network create --driver bridge --internal \
  --opt com.docker.network.bridge.name=br-avsandbox \
  --opt com.docker.network.bridge.enable_icc=false --subnet 172.29.250.0/24 avintra-sandbox-net
sudo env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock docker run -d --name avintra-sandbox-egress --restart unless-stopped \
  --user 13:13 --read-only --cap-drop ALL --security-opt no-new-privileges:true \
  --tmpfs /var/log/squid:uid=13,gid=13,size=32m --tmpfs /var/spool/squid:uid=13,gid=13,size=16m --tmpfs /run:uid=13,gid=13,size=1m \
  -v /opt/avintra/sandbox/squid.conf:/etc/squid/squid.conf:ro \
  -v /opt/avintra/sandbox/allowlist.txt:/etc/squid/allowlist.txt:ro \
  ubuntu/squid:6.6-24.04_edge
sudo env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock docker network connect --ip 172.29.250.2 avintra-sandbox-net avintra-sandbox-egress
```

Add `-e SANDBOX_NETWORK=avintra-sandbox-net -e SANDBOX_PROXY_URL=http://172.29.250.2:3128` to the `sandbox-api` container command.

On each platform server (`avweb01`, `avweb02`):

1. In `/opt/avintra/.env`, remove `sandbox` and `sandbox-egress` from `COMPOSE_PROFILES`, remove `SANDBOX_DOCKER_SOCKET` if it is set, keep `SANDBOX_ENABLED=true`, set `SANDBOX_API_URL=https://<sandbox host>` (the deploy refuses any other `http://` address), and keep the same `SANDBOX_API_TOKEN` as the sandbox server. `llmpipeline-api` reads the whole `.env` through `env_file`, so it uses that URL.
2. Deploy. It removes the local `sandbox-api` container. Remove any local sandboxes, egress container and sandbox network left from an earlier local setup (disposable):

```sh
sudo docker rm -f $(sudo docker ps -aq --filter label=avintra.sandbox=1) 2>/dev/null
sudo docker rm -f avintra-sandbox-egress 2>/dev/null
sudo docker network rm avintra-sandbox-net 2>/dev/null || true
```

3. Verify `curl -fsS <SANDBOX_API_URL>/healthz` from a platform server, run a Home chat sandbox run and confirm it appears in **Tenant admin → Code audit**, and run the security checks on the sandbox server: `SANDBOX_TEST_URL=http://127.0.0.1:4007 SANDBOX_TEST_TOKEN=<token> tests/sandbox/run-security-checks.sh` (the dedicated socket turns on the boundary check). Restart the sandbox server's `sandbox-api` container after each release with the new `$TAG` images.

### Upgrade gVisor (runsc)

Watch gVisor releases and security fixes:

- GitHub releases: <https://github.com/google/gvisor/releases> (GitHub **Watch → Custom → Releases**, or the Atom feed `https://github.com/google/gvisor/releases.atom`).
- GitHub security advisories: <https://github.com/google/gvisor/security/advisories>. Check both at least monthly and act immediately when a release or advisory mentions a security fix.

Upgrade one server at a time, during a quiet window (restarting a daemon briefly interrupts new sandbox creation; `live-restore` keeps running sandboxes):

1. Pick the newest `runsc` release tag, download the `runsc` and `containerd-shim-runsc-v1` assets (x86-64) per <https://gvisor.dev/docs/user_guide/install/>, and verify their checksums.
2. Install the binaries:

```sh
sudo install -m 755 runsc /usr/local/bin/runsc
sudo install -m 755 containerd-shim-runsc-v1 /usr/local/bin/containerd-shim-runsc-v1
/usr/local/bin/runsc --version
```

3. Keep runtime config: shared mode uses `runsc` registered in `/etc/docker/daemon.json` (re-run `sudo runsc install` only if needed; it rewrites that file, so keep your other keys). Dedicated mode uses `/etc/avintra/sandbox/daemon.json` with `"path": "/usr/local/bin/runsc"` and `"runtimeArgs": ["--platform=systrap"]`; keep those and apply any updated copy from `/opt/avintra/sandbox/daemon.json`.
4. Restart the affected daemons: `sudo systemctl restart docker` (shared), `sudo systemctl restart avintra-sandbox-dockerd` (dedicated), and restart `sandbox-api` on that host (in `/opt/avintra`, `docker compose restart sandbox-api`; on a dedicated sandbox server, recreate the container) so its start reaps leftovers.
5. Verify `sudo env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock docker run --rm --runtime=runsc hello-world` (dedicated) and/or `docker run --rm --runtime=runsc hello-world` (shared), `/healthz`, then run `tests/sandbox/run-security-checks.sh` (with `SANDBOX_TEST_DEDICATED_DOCKER=1` where the dedicated service is on). Every check must pass.
6. Roll back by reinstalling the previous binaries, restarting the daemon, and rerunning the checks; no data is migrated.

### Check isolation before real use (Phase 0)

On the server, once after install and after any image or runtime change:

1. `docker run --rm --runtime=runsc --read-only --cap-drop ALL --memory 1g --pids-limit 256 --network none --tmpfs /workspace python:3.12-slim python -c "print(1)"` prints `1`. With the dedicated Docker service, prefix the command with `sudo env DOCKER_HOST=unix:///run/avintra-sandbox/docker.sock`.
2. Run `tests/sandbox/run-security-checks.sh` from a checkout of the deployed commit. It finds `sandbox-api`, runs fork-bomb, memory, output-flood, network, secret, filesystem, privilege, path-traversal, and cross-user checks against it, and removes its sandboxes. Every check must pass and `docker compose ps` must still show everything healthy. With the dedicated Docker service it also checks the daemon boundary (`SANDBOX_TEST_DEDICATED_DOCKER=1`, see "Dedicated Docker service"); with the dedicated sandbox server, run the script on the sandbox server with `SANDBOX_TEST_URL=http://127.0.0.1:4007` and its token.
3. Keeper uid: the container's keeper process runs as uid 10002 and code as 10001, so the cleanup after a timeout cannot stop the container. The security run covers this through the timeout checks; if one leaves the container exited, stop and report it.
4. Restart Docker (`sudo systemctl restart docker`; with the dedicated service, `sudo systemctl restart avintra-sandbox-dockerd`) with a sandbox running: it survives and is reaped later, or is removed at the next `sandbox-api` start. Kill `sandbox-api` mid-run and start it again: the leftover container is removed.

### Allow package installs (optional)

Without this, sandboxes have no network and `pip install` fails (the model is told and carries on). To allow PyPI only:

1. In shared mode, add `sandbox-egress` to the `COMPOSE_PROFILES` list (for example `db,sandbox,sandbox-egress`). With the dedicated Docker service, leave `sandbox-egress` out of `COMPOSE_PROFILES` (the deploy refuses it there and runs the proxy on the sandbox daemon instead). In both modes set `SANDBOX_NETWORK=avintra-sandbox-net` and `SANDBOX_PROXY_URL=http://172.29.250.2:3128` in `.env` (the fixed address of the `sandbox-egress` container, not a hostname: the sandboxes cannot resolve names, and the firewall allows only that address on port 3128). The hosts allowed are in `/opt/avintra/sandbox/allowlist.txt` on the server (the deploy downloads it from `deploy/docker/sandbox/allowlist.txt` in the repository and overwrites it every time, so change the repository file, not the server copy): exactly `pypi.org` and `files.pythonhosted.org`, never a wildcard.
2. Deploy once. It downloads `/opt/avintra/sandbox/`, then stops with a message that the firewall unit (`avintra-sandbox-firewall`) must be running first (`sandbox-egress needs the avintra-sandbox-firewall unit running first`, or `the sandbox proxy needs the avintra-sandbox-firewall unit running first` with the dedicated service); that is expected, because the deploy never installs the unit. The unit keeps sandboxes from reaching the host and leaves only the proxy open (sandboxes also cannot reach each other: the unit opens only the proxy port on the network, and `enable_icc` is off on it). With the dedicated Docker service it also gives the proxy its route out, since that daemon leaves the firewall alone.
3. On the server, install the firewall unit and check it prints `active`:

```sh
sudo install -m 644 /opt/avintra/sandbox/avintra-sandbox-firewall.service /etc/systemd/system/
sudo systemctl daemon-reload && sudo systemctl enable --now avintra-sandbox-firewall
systemctl is-active avintra-sandbox-firewall
```

4. Deploy again, then run the security checks again with `SANDBOX_TEST_EXPECT_PROXY=1` (and `SANDBOX_TEST_DEDICATED_DOCKER=1` with the dedicated service).

### Operate it

- Sandboxes are removed after 3 minutes idle or 4 hours of life, sooner when room is needed ("Capacity and limits"), and leftovers are removed at `sandbox-api` start.
- Every run that executes, failed runs included, is posted by the LLM Pipeline through the Workspace API under the user's sign-in token, with a short-lived token the pipeline signs with `JWT_SECRET_KEY` so a person cannot post entries themselves, as a code audit entry in the Workspace database: person, workspace, conversation, receive time, redacted code (no stdout or stderr), outcome, exit code, duration, sandbox id, error, and produced file names only (never file contents). Calls refused before a run starts (oversized code, a busy sandbox, a stale workspace, or no sandbox) execute nothing and are not audited. Code an automation runs is recorded by the Workspace API itself, with the automation and run instead of a conversation; if the reply is lost, the entry holds the code SHA-256 without the code and says the code may have run. Those entries are outside the per-minute limits below and have their own cap of 200,000 per workspace, at which automations are refused code runs until retention frees space. The server records its receive time and computes the code SHA-256 over the stored redacted code. The sandbox service redacts code with patterns before it is sent, which is not a guarantee, so avoid printing secrets. The LLM Pipeline posts each entry in the background, so a slow Workspace API never delays the run: it keeps up to 1,000 entries in memory and retries a failed upload for about a minute (4 attempts, each with a fresh token), and every entry carries a unique id so a retry is never stored twice. An entry is lost, with a `sandbox_audit_entry_lost reason=<reason>` warning in the LLM Pipeline log that holds the whole entry (count them with `docker logs llmpipeline-api 2>&1 | grep -c sandbox_audit_entry_lost`), when the Workspace API stays down or refuses it for a minute (`rejected_5xx` or `failed_*`, including a token that expired meanwhile), when the LLM Pipeline restarts while entries wait, or when 1,000 entries are already waiting (`queue_full`). The Workspace API accepts at most about 20 entries a minute per person, 120 a minute per workspace and 200,000 stored per workspace (`CodeAuditIngest` in its `appsettings.json`; the daily retention job frees space; counted just before each insert, so a simultaneous burst can pass slightly over), refuses the rest with 429, and logs each refusal. Skill-script runs are included. The sandbox service writes no audit files and holds no database or Workspace credential. Tenant admins open **Tenant admin → Code audit** (`/tenant/code-audit`) to search by person, conversation, date and outcome, open the code that ran, export the filtered trail as CSV (capped at the newest 10,000 matching entries), and set the workspace's retention (90 days by default). A daily job at 02:00 UTC removes entries older than the retention period. Audit entries from other workspaces never appear.
- The old `avintra_sandbox-audit` JSONL volume is no longer written after this release; remove it once its old logs are no longer needed (`docker volume rm avintra_sandbox-audit`).
- The sandbox image is pulled at each deploy and follows the keep-3 image rule (on both daemons when the dedicated Docker service is on); rolling back to an older release downloads it again.
- Turn it off: set `SANDBOX_ENABLED=false`, remove `sandbox` and `sandbox-egress` from the `COMPOSE_PROFILES` list (keep the others, such as `db`), then `docker compose up -d --remove-orphans` and `docker ps -a --filter label=avintra.sandbox=1` should list nothing. With the dedicated Docker service, also stop it (`sudo systemctl disable --now avintra-sandbox-dockerd`) and remove `/var/lib/avintra-sandbox-docker` when no longer needed.

## Check chat routing on two servers

A chat's pending tool approval lives in the LLM Pipeline process, so every turn of a conversation, approval decisions included, must reach the same server. Production (`avintra.aventisia.com`) sits behind a load balancer across `avweb01` and `avweb02`. Each nginx adds `X-Served-By: $hostname` (step 5), so the check can report which server answered each turn.

Run from any machine that can reach the public address, with a Workspace member's sign-in bearer token:

```sh
ROUTING_CHECK_TOKEN='<bearer token>' python3 tests/routing/check-chat-routing.py \
  --url https://avintra.aventisia.com --turns 6
```

It creates a landing conversation through the public address, sends one turn at a time to that conversation, and prints the server that answered each turn. If the workspace has no default model, pass `--model-provider` and `--model-id`; to reuse an existing conversation, pass `--conversation-id`. It exits 1 when turns land on more than one server, and 2 when the header is missing, a turn fails (non-2xx, not an event stream, empty stream, or an SSE error), or the conversation cannot be created. Use the UAT URL and a UAT token for `uat-avintra.aventisia.com`.

If the servers differ, keep one conversation on one server at the load balancer in front of the app host:

- **Sticky cookie (preferred):** enable session affinity with a cookie for the app host (for example HAProxy `cookie SERVERID insert indirect nocache` on the app backend, or the equivalent in your load balancer). The check keeps its cookie and reports one server.
- **Or `ip_hash`:** if the load balancer is nginx, add `ip_hash;` to the app `upstream` block; each public address then stays on one server (clients behind one NAT or proxy share a server).

Rerun the check after the change: all turns must report the same server. Rerun it after a server deploy or load-balancer change too. A dedicated sandbox server does not change this, because approvals live in the LLM Pipeline server, not in the sandbox.

## Back up

- **`/opt/avintra/.env`**, off the server. Without its secrets the data cannot be read.
- **Container database:** `docker compose exec -T postgres pg_dumpall -U avintra | gzip > avintra-$(date +%F).sql.gz` (volume `avintra_pgdata`; `down -v` deletes it).
- **`/var/www/aventisia.com/files`.**
- **PostgreSQL on this server:** `sudo -u postgres pg_dumpall | gzip > avintra-$(date +%F).sql.gz`.
- Aventisia's PostgreSQL server and Azure Storage have their own backups.

## Everyday tasks

In `/opt/avintra`:

| Task                 | Command                                                                            |
| -------------------- | ---------------------------------------------------------------------------------- |
| What is running      | `grep AVINTRA_TAG .env`, `docker compose ps`, `tail deploy.log`                    |
| Follow a log         | `docker compose logs -f --tail=200 <service>` (.NET also writes `logs/<service>/`) |
| Apply `.env` changes | `docker compose up -d` (`restart` does not reload settings)                        |
| Restart everything   | `docker compose up -d --force-recreate`                                            |
| Stop everything      | `docker compose down` (keeps data)                                                 |

Services: `frontend`, `accounts-api`, `workspace-api`, `llmpipeline-api`, `corsair-api`, `livekit`, `docs`, `global-admin-app`, `global-admin-api`, `postgres`, and with the code sandbox `sandbox-api` and `sandbox-egress`. With a dedicated sandbox server, `sandbox-api` runs there instead and the platform servers run neither; with the dedicated Docker service, `sandbox-api` runs against `avintra-sandbox-dockerd`.

## Troubleshooting

| Problem                                                                 | Check                                                                                    |
| ----------------------------------------------------------------------- | ---------------------------------------------------------------------------------------- |
| "images for … not found"                                                | CI run for that commit failed or unfinished; on production `AVINTRA_TAG_PREFIX` is empty |
| "pull access denied" for `avintra-global-admin`                         | `deploy` not logged in to Docker Hub (step 2)                                            |
| GitHub Actions can't connect                                            | `DEPLOY_HOST`, `DEPLOY_KNOWN_HOSTS` (rerun `ssh-keyscan`), `authorized_keys` (step 7)    |
| "Permission denied (publickey,password)"                                | `journalctl -u ssh`: "not listed in AllowUsers" means add `deploy` (step 7)              |
| **Deploy production** skipped or waiting                                | Runs only from `main`, after reviewer approval                                           |
| "is not answering"                                                      | `docker compose ps`, then the failing service's log; usually a wrong setting             |
| "release versions are main builds"                                      | UAT takes a full SHA                                                                     |
| "… is missing from .env"                                                | See **Servers set up before the single `.env`**                                          |
| "… is GENERATE\_ON\_FIRST\_DEPLOY on a server that has deployed before" | Restore the secret from backup                                                           |
| Accounts/Workspace won't start: edition                                 | Set both `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY`; server must reach Global Admin  |
| Accounts/Workspace won't start: `RAZORPAY_*`                            | `RAZORPAY_ENABLED=true` needs all three keys                                             |
| Global Admin CORS error                                                 | `EXTRA_CORS_ORIGINS` = `https://<Global Admin host>`                                     |
| 502 Bad Gateway                                                         | `docker compose ps`, `sudo nginx -t`                                                     |
| `host not found in set_real_ip_from`                                    | `LOAD_BALANCER_ADDRESS` still in `nginx.conf`                                            |
| `unknown directive "http2"` or `… directive is duplicate`               | nginx older than 1.25.1, or a bare-metal `common_*.conf` left in `conf.d`                |
| Load balancer marks server down                                         | `/health` check in step 9; `sudo systemctl status nginx`                                 |
| All visitors show the LB address / "too many requests"                  | `set_real_ip_from` doesn't match the load balancer's address                             |
| Live updates stop or reconnect                                          | A `location` with its own `proxy_set_header` lost the WebSocket headers (step 5 rules)   |
| CSP error in browser, Razorpay won't open                               | Add the source to `avintra-headers.conf` (docs: its own server block), reload            |
| Call recording "could not be played", CSP `media-src` error             | `media-src` in `avintra-headers.conf` must list the storage account's `https://<account>.blob.core.windows.net`; UAT and production use different accounts |
| Voice calls fail                                                        | `LIVEKIT_WS_URL`, nginx `/livekit/`, 7881/tcp and 7882/udp open in both firewalls        |
| `ECONNREFUSED 127.0.0.1:5432` or `127.0.1.1:5432`                       | `POSTGRESQL_HOST` is `localhost` or the server's name: use its private IP (step 4)       |
| Database connection refused or times out                                | `listen_addresses`, then the firewall: PostgreSQL on this server, the `ufw allow … 5432` rule; on another server, its firewall and the cloud firewall (step 4) |
| `no pg_hba.conf entry for host "…"`                                     | Add the address the error names: the `172.16.0.0/12` line for PostgreSQL on this server, this server's IP for one on another server (step 4) |
| `no pg_hba.conf entry … no encryption`                                  | The line is `hostssl`: set `POSTGRESQL_SSL_MODE` in `.env` and run `docker compose up -d` (step 4) |
| Container database unreachable                                          | `COMPOSE_PROFILES=db`, `POSTGRESQL_HOST=postgres`                                        |
| Runner/desktop download missing or old                                  | Copy `files/binaries/` from another server of the branch; check `AVINTRA_FILES_ROOT`     |
| Publish script `Permission denied`                                      | Folder owners from step 2                                                                |
| `sandbox-api` unhealthy or "the code sandbox is not available"          | `docker compose logs sandbox-api`: `runsc` missing or Docker group id; dedicated Docker service: `systemctl status avintra-sandbox-dockerd` and `SANDBOX_DOCKER_SOCKET` (Code sandbox) |
| Sandbox says "busy" or "Limit reached"                                  | "Another of this user's chats" is their own run, so wait for it; "this server is busy" is `SANDBOX_MAX_RUNNING`, `SANDBOX_MAX_LIVE` or free memory; "Limit reached" names the person or workspace limit (Capacity and limits); `/metrics` counts each |
| Chat approval "not found" or turns land on different servers           | Run "Check chat routing on two servers"; give the load balancer a sticky cookie or nginx `ip_hash` |

## Switch a server from bare metal

Bare metal stays installed but stopped, so you can go back.

1. Do steps 1–7 except 5, copying every secret, database setting and `ON_PREM_ADMIN_EMAIL` from bare metal. A local PostgreSQL needs its private IP, not `localhost` (step 4, **PostgreSQL installed on this server**).
2. Stop and disable `accounts_apis`, `workspace_apis`, `globaladmin_apis`, `llmpipeline_apis`, `corsair_apis`; remove any standalone `livekit` container. Downtime starts.
3. nginx: `sudo cp -a /etc/nginx /etc/nginx.bare-metal`, then step 5 (the load balancer address: `grep set_real_ip_from /etc/nginx.bare-metal/nginx.conf`). Before `nginx -t`:
   - Move CRM and Atlas `location` blocks from `conf.d/avplatform.app.conf` to `aventisia-apps.d/crm.conf` and `atlas.conf`, without `include` lines.
   - `cd /etc/nginx/conf.d && sudo rm avplatform.app.conf docs.aventisia.com.conf globaladmin.aventisia.com.conf common_*.conf`
   - Delete `include /etc/nginx/conf.d/common_….conf;` lines from the remaining `conf.d` files.
4. Deploy (step 8) and check (step 9).

To go back:

```sh
cd /opt/avintra && docker compose down
sudo systemctl enable --now accounts_apis workspace_apis globaladmin_apis llmpipeline_apis corsair_apis
sudo mv /etc/nginx /etc/nginx.docker && sudo cp -a /etc/nginx.bare-metal /etc/nginx && sudo nginx -t && sudo systemctl reload nginx
```

Then stop GitHub Actions deploying it (UAT: remove the `authorized_keys` line; production: stop running **Deploy production** for it). Jenkins is retired, so the bare-metal services stay on the last build it installed.

## Servers set up before the single `.env`

Old servers have `env/*.env` files that are no longer read. Merge them once:

```sh
cd /opt/avintra
sudo -u deploy sh -c 'cat .env env/*.env | grep -E "^[A-Z0-9_]+=." | sort -u > .env.merged && chmod 600 .env.merged'
sudo -u deploy cut -d= -f1 .env.merged | uniq -d   # must print nothing
sudo -u deploy sh -c 'mv .env .env.before-merge && mv .env.merged .env'
```

If a name prints, keep the right line in `.env.merged` and rerun the last line. Delete `env/` and `.env.before-merge` after the next successful deploy.

## Remove Avintra from a server

Follow [SELF-HOSTING.md → Remove Avintra](SELF-HOSTING.md#remove-avintra), except:

- Delete only `/var/www/aventisia.com/files` and `temp-files`.
- Also delete `/etc/nginx/snippets/avintra-*.conf` and `/etc/nginx/aventisia-apps.d` (move any app still in use first).
- Keep `/etc/ssl/avplatform` and the TLS lines in `nginx.conf` while other sites run.
- Delete the server's GitHub environment.
