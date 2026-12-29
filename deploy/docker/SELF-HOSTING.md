# Self-host Avintra with Docker

Run Avintra on a Linux server of your own, using the public Avintra Docker images. Follow the steps in order: each one builds on the previous one.

Run every command on the server. Wherever you see `avintra.example.com`, use your own host name. Where a step differs between Linux families, it gives commands for **Ubuntu and Debian** and for the **Red Hat family** (Red Hat Enterprise Linux, Rocky Linux, AlmaLinux); use the ones for your server.

## What runs where

| Part | Where |
| --- | --- |
| Avintra web apps and services, including voice calls | Docker containers on your server |
| Database | PostgreSQL in a container on the same server (the default), or your own PostgreSQL server |
| Knowledge base search | The same PostgreSQL database (pgvector); Qdrant is optional |
| HTTPS | nginx on the server, with a free Let's Encrypt certificate or your own |
| Uploaded files | Your Azure Storage account |

## Requirements

- A server on x86-64 (amd64) with `sudo` access: 2 vCPU, 8 GB RAM and 100 GB SSD, running one of:
  - Ubuntu 22.04+ or Debian 12+
  - Red Hat Enterprise Linux 8+, Rocky Linux 8+ or AlmaLinux 8+
- A host name, such as `avintra.example.com`, whose DNS record points at the server's public IP address.
- These inbound ports open in your cloud firewall: 22 (SSH), 80 and 443 (web), 7881/tcp and 7882/udp (voice calls).
- An Azure Storage account and its connection string (Azure portal → your storage account → **Access keys**).
- An email address for the first admin account.
- **Recommended:** API keys for the AI providers you want to use, such as OpenAI, Anthropic, Google Gemini or OpenRouter. Avintra runs without them, but AI features then work only for spaces that add their own key. See **AI provider keys** in step 4.
- **Commercial or Enterprise edition only:** the tenant ID and instance key you received from Aventisia.
- **Optional:** SMTP details for sending email (invitations, password resets), OAuth apps for Google, GitHub or Microsoft sign-in, and a Qdrant URL and API key.

## Install

### Step 1: Install Docker

Install Docker Engine and the Docker Compose plugin by following Docker's official guide for your system:

- [Ubuntu](https://docs.docker.com/engine/install/ubuntu/)
- [Debian](https://docs.docker.com/engine/install/debian/)
- [Red Hat Enterprise Linux](https://docs.docker.com/engine/install/rhel/)
- [Rocky Linux and AlmaLinux](https://docs.docker.com/engine/install/centos/) (they use Docker's CentOS packages)

Use the installation from Docker's own package repository, not the `docker.io` or `podman-docker` packages that come with the system.

Start Docker and make it start at boot. The Red Hat family does not do this on install; on Ubuntu and Debian the command changes nothing:

```sh
sudo systemctl enable --now docker
```

Check the installation:

```sh
docker --version                  # Docker Engine is installed
docker compose version            # the Compose plugin is installed
systemctl is-enabled docker       # prints "enabled": Docker starts at boot
sudo docker run --rm hello-world  # prints "Hello from Docker!"
```

Then turn on log rotation so container logs cannot fill the disk:

```sh
sudo tee /etc/docker/daemon.json <<'EOF'
{ "log-driver": "json-file", "log-opts": { "max-size": "50m", "max-file": "5" }, "live-restore": true }
EOF
sudo systemctl restart docker
sudo docker info --format '{{.LoggingDriver}} {{.LiveRestoreEnabled}}'   # prints "json-file true"
```

### Step 2: Create the user and folders

Avintra lives in `/opt/avintra` and runs as a user named `deploy`. Uploaded files, integration definitions and downloads are kept in `/var/www/avintra`. To use another folder, also change `AVINTRA_FILES_ROOT` in `/opt/avintra/.env` (step 4).

```sh
sudo useradd --create-home --shell /bin/bash deploy
sudo usermod -aG docker deploy
sudo install -d -o deploy -g deploy -m 750 /opt/avintra /opt/avintra/logs
sudo mkdir -p /var/www/avintra/files /var/www/avintra/temp-files
```

### Step 3: Download a release

Choose a release from the [Avintra releases](https://github.com/aventisia/avintra/tags), for example `v0.3.2`. Download its deploy script and settings template:

```sh
REF=v0.3.2   # the release you chose
B=https://raw.githubusercontent.com/aventisia/avintra/$REF/deploy/docker
curl -fsSL -o /tmp/deploy.sh $B/deploy.sh
sudo -u deploy curl -fsSL -o /opt/avintra/.env $B/.env.example
sudo chmod 600 /opt/avintra/.env
```

Read the deploy script before you install it. This opens it in a viewer; scroll with the arrow keys and press `q` to close it:

```sh
less /tmp/deploy.sh
```

Then install it. It belongs to root, so the `deploy` user cannot change it:

```sh
sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh
ls -l /opt/avintra/deploy.sh /opt/avintra/.env   # lists both files
```

### Step 4: Fill in the settings

Every setting lives in one file, `/opt/avintra/.env`. Open it (on the Red Hat family, install nano first with `sudo dnf install -y nano`, or use `vi` instead):

```sh
sudo -u deploy nano /opt/avintra/.env
```

Replace the four `CHANGE_ME` values at the top:

| Setting | Value |
| --- | --- |
| `APP_BASE_URL` | `avintra.example.com`, without `https://` |
| `LIVEKIT_WS_URL` | `wss://avintra.example.com/livekit` |
| `ON_PREM_ADMIN_EMAIL` | The first admin's email address |
| `AZURE_BLOB_STORAGE_CONNECTION_STRING` | Your Azure Storage connection string |

Then set any of the optional sections below that you need, and save: in nano, `Ctrl+O` then `Enter`, then `Ctrl+X` to exit. Put single quotes around any value that contains a `$`. Leave everything else as it is:

- **Database:** already set up for PostgreSQL running on this server. Change it only to use your own (see below).
- **Secrets:** the settings that read `GENERATE_ON_FIRST_DEPLOY` (the sign-in key, the encryption keys, the database password and the voice-call keys) get random values the first time you run the deploy script in step 7. The one exception: if you are moving an existing Avintra installation's data to this server, replace them with that installation's values first, or the data cannot be read.
- **Optional features:** uncomment the lines in the template for email (`SMTP_*`, for invitations and password resets), sign-in with Google, GitHub or Microsoft (`GOOGLE_OAUTH_*`, `GITHUB_OAUTH_*`, `MICROSOFT_SSO_*`; register `https://avintra.example.com/accounts/sso-redirect` as the redirect URL in each OAuth app), and Qdrant as an extra vector store (`QDRANT_URL`, `QDRANT_API_KEY`; knowledge bases use PostgreSQL by default). Tenant Twilio settings for voice calls are entered in Workspace; the template's `VOICE_*` lines override the callback URLs, the worker token lifetime, and the hourly widget and phone call limits.

#### Use your own PostgreSQL (optional)

By default Avintra runs PostgreSQL in a container on this server, with a generated password, and you change nothing. To use a PostgreSQL server you already run instead:

| Setting | Value |
| --- | --- |
| `COMPOSE_PROFILES` | Empty, so the database container does not start |
| `POSTGRESQL_HOST` | Its IP address, or a host name that DNS resolves (containers do not read this server's `/etc/hosts`); never `localhost` or `127.0.0.1` (inside a container, that is the container itself) |
| `POSTGRESQL_PORT` | Its port, if not `5432` |
| `POSTGRESQL_USERNAME`, `POSTGRESQL_PASSWORD` | Its login |
| `POSTGRESQL_SSL_MODE` | Unset, or `require` to encrypt the connection (see below) |

Your PostgreSQL needs the [pgvector](https://github.com/pgvector/pgvector) extension, and its user must be allowed to create databases. Avintra creates and upgrades its own databases. It must also accept the containers' connections, which depends on where it runs:

- **On this server:** set `POSTGRESQL_HOST` to this server's private IP, add that IP to `listen_addresses`, and add a `pg_hba.conf` entry for `172.16.0.0/12` (Docker's networks).
- **On another server:** Docker sends the containers' traffic out from this server's own address. On the database server, add an IP that `ip -4 addr` shows there to `listen_addresses` (a cloud server often shows only its private IP, even when you connect to its public one), add a `pg_hba.conf` entry for this server's IP (its private IP on a shared private network, otherwise its public IP), restart PostgreSQL, and open the PostgreSQL port in that server's firewall to this server only. Prefer a private network. Over the internet, turn on SSL in PostgreSQL, write `hostssl` entries so unencrypted logins are refused, and set `POSTGRESQL_SSL_MODE=require`, or `verify-full` when the certificate comes from a public CA and names `POSTGRESQL_HOST`, which also checks the certificate.

#### AI provider keys (optional)

These keys let every space use AI models without adding a key of its own. Uncomment and set the ones for the providers you use:

| Setting | Without it |
| --- | --- |
| `OPENAI_API_KEY` | No OpenAI models, no default chat model (unless `GEMINI_API_KEY` is set), no knowledge base indexing (it uses OpenAI embeddings), no OpenAI voice calls |
| `GEMINI_API_KEY` | No Google Gemini models or Gemini voice calls |
| `CLAUDE_API_KEY` | No Anthropic Claude models |
| `OPENROUTER_API_KEY` | No models through OpenRouter |
| `DEEPINFRA_API_KEY` | No DeepInfra models |
| `ELEVENLABS_API_KEY` | No ElevenLabs speech-to-text or text-to-speech |

> **Warning:** with no provider key set, Avintra still starts and everything outside AI works, but chat, agents, knowledge bases and voice calls fail with "The AI model isn't configured" until an admin adds their own provider key as a Vault credential and sets the model to use it. We recommend setting at least `OPENAI_API_KEY`.

When an agent or model is set to use a Vault credential, Avintra uses that key instead of the one in `.env`.

For everything except chat agents and Home chat, Avintra connects to OpenRouter directly: the OpenRouter address (the default, `OPENROUTER_API_URL`, or the one in a credential) must be a public `http(s)` address, and `HTTP_PROXY` and `HTTPS_PROXY` are ignored. A gateway on a private network, or a server that reaches the internet only through a proxy, does not work for these calls.

#### Edition

| Edition | What to set |
| --- | --- |
| Community | Nothing: leave `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` commented out |
| Commercial or Enterprise | Uncomment and set `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY`. The server must be able to reach Aventisia over HTTPS, because it checks the licence at startup and once a day |

Avintra refuses to start if only one of the two values is set.

#### Code sandbox (optional, Commercial or Enterprise)

The chat assistant can run Python in isolated containers. It needs gVisor on the server and gives one service access to the Docker socket (or a dedicated Docker service for sandboxes), so it is off by default and written up for Aventisia's own servers in [HOSTING.md, "Code sandbox"](HOSTING.md#code-sandbox-optional); follow that section, using `/opt/avintra` here as there.

### Step 5: Set up HTTPS with nginx

Install and start nginx.

**Ubuntu and Debian:**

```sh
sudo apt-get install -y nginx
```

**Red Hat family:** also let nginx pass requests to Avintra, which SELinux blocks by default.

```sh
sudo dnf install -y nginx
sudo systemctl enable --now nginx
sudo setsebool -P httpd_can_network_connect 1
```

Get a certificate in one of two ways:

- **Free Let's Encrypt certificate.** The server must be reachable from the internet on port 80.

  Ubuntu and Debian:

  ```sh
  sudo apt-get install -y certbot python3-certbot-nginx
  sudo certbot certonly --nginx -d avintra.example.com
  ```

  Red Hat family: certbot comes from the [EPEL](https://docs.fedoraproject.org/en-US/epel/getting-started/) repository. The first two lines turn it on for Rocky Linux and AlmaLinux; on Red Hat Enterprise Linux, follow the EPEL guide instead of them.

  ```sh
  sudo dnf install -y epel-release
  sudo crb enable
  sudo dnf install -y certbot python3-certbot-nginx
  sudo systemctl enable --now certbot-renew.timer
  sudo certbot certonly --nginx -d avintra.example.com
  ```

- **Your own certificate**, for example from your company's certificate authority. You need one PEM file with your certificate followed by its intermediate certificates, and the private key. If they came as separate files, join them first with `cat your-cert.crt intermediate.crt > fullchain.pem`. Then copy both into place:

  ```sh
  sudo install -d -m 755 /etc/ssl/avintra
  sudo install -m 644 fullchain.pem /etc/ssl/avintra/fullchain.pem
  sudo install -m 600 privkey.pem /etc/ssl/avintra/privkey.pem
  ```

Create the site configuration. The same path works on every Linux family:

```sh
sudo nano /etc/nginx/conf.d/avintra.conf
```

Paste the whole configuration below, including the `map` block at its top, then replace `avintra.example.com` with your host name everywhere in the file. With your own certificate, also change the `ssl_certificate` line to `/etc/ssl/avintra/fullchain.pem` and the `ssl_certificate_key` line to `/etc/ssl/avintra/privkey.pem`.

```nginx
# Lets the Avintra desktop app talk to its local helper.
map $http_user_agent $avintra_csp_desktop {
    ~^AvintraDesktopApp "http://ipc.localhost ws://127.0.0.1:*;";
    default "";
}

server {
    listen 80;
    server_name avintra.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name avintra.example.com;

    ssl_certificate     /etc/letsencrypt/live/avintra.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/avintra.example.com/privkey.pem;
    ssl_session_cache   shared:SSL:10m;
    ssl_session_timeout 10m;
    server_tokens off;

    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header X-Frame-Options "DENY" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Permissions-Policy "camera=(), microphone=(self), geolocation=(), fullscreen=(self), payment=(), usb=()" always;
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' https://fonts.gstatic.com data:; media-src 'self' blob: https://<storage-account>.blob.core.windows.net; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; frame-src 'self'; connect-src 'self' blob: https://avintra.example.com $avintra_csp_desktop;" always;

    client_max_body_size 100M;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $remote_addr;
    proxy_set_header X-Forwarded-Proto $scheme;
    proxy_connect_timeout 600s;
    proxy_send_timeout 600s;
    proxy_read_timeout 600s;

    location = / { return 301 /accounts/; }

    # APIs. Sign-in and stored-credential responses are never compressed.
    location ~ ^/accounts/api/(auth|me) {
        gzip off;
        rewrite ^/accounts/api/(.*)$ /api/$1 break;
        proxy_pass http://127.0.0.1:4000;
    }
    location /accounts/api/    { proxy_pass http://127.0.0.1:4000/api/; }
    location ~ ^/workspace/api/vault-credential {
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

    # Voice calls: a long-lived WebSocket.
    location /livekit/ {
        proxy_pass http://127.0.0.1:7880/;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
        proxy_buffering off;
        proxy_read_timeout 86400s;
        proxy_send_timeout 86400s;
    }

    # The chat preview sends its own stricter headers, so the ones above must not apply.
    location = /workspace/chat-preview.html {
        add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
        proxy_pass http://127.0.0.1:8080;
    }

    # The voice widget is embedded in customer pages; the frontend container sends its
    # own widget headers, and this location's add_header keeps the host's frame policy off it.
    location = /workspace/voice-widget.html {
        add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
        proxy_pass http://127.0.0.1:8080;
    }

    # Web apps.
    location /accounts/  { proxy_pass http://127.0.0.1:8080; }
    location /workspace/ { proxy_pass http://127.0.0.1:8080; }
    location /studio/    { proxy_pass http://127.0.0.1:8080; }

    # Runner App and desktop app downloads. Everything else in the files folder stays private.
    location /files/binaries/ {
        proxy_pass http://127.0.0.1:4000/api/binaries/;
        send_timeout 300s;
    }
    location /files/scripts/ { proxy_pass http://127.0.0.1:4000/api/scripts/; }
}
```

Do not add any other routes. In particular, never expose port 4006: the integrations service behind it has no sign-in of its own, and never serve the files folder directly: it holds integration definitions and skills.

Behind your own load balancer or reverse proxy, add these two lines under `server_tokens off;`, with the address it connects from, so Avintra sees each visitor's real address:

```nginx
    set_real_ip_from 10.0.0.5;
    real_ip_header   X-Forwarded-For;
```

Check the configuration and load it:

```sh
sudo nginx -t && sudo systemctl reload nginx
```

- nginx 1.25.1 and newer warn that `listen ... http2` is deprecated. The warning is harmless; to silence it, change `listen 443 ssl http2;` to `listen 443 ssl;` and add `http2 on;` on the next line. Older versions reject `http2 on;`, so keep the original line on them.
- `unknown "avintra_csp_desktop" variable` means the `map` block at the top of the configuration is missing; paste it back in.

Certificate renewal:

- Let's Encrypt: certbot renews the certificate automatically. Check it with `sudo certbot renew --dry-run`.
- Your own certificate: before it expires, replace the two files in `/etc/ssl/avintra/` and run `sudo nginx -t && sudo systemctl reload nginx`.

### Step 6: Turn on the firewall

Turn on the server's own firewall and open only the ports Avintra needs: SSH, HTTP, HTTPS and the two voice ports. Keep the same ports open in your cloud provider's firewall.

If SSH on this server listens on a port other than 22, open that port too, in the place the comment shows, or you lose your connection.

**Ubuntu and Debian** (UFW):

```sh
sudo apt-get install -y ufw
sudo ufw allow 22/tcp     # SSH; add your own SSH port here if it is not 22
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 7881/tcp
sudo ufw allow 7882/udp
sudo ufw --force enable
```

**Red Hat family** (firewalld):

```sh
sudo dnf install -y firewalld
sudo firewall-offline-cmd --add-service=ssh   # add --add-port=<port>/tcp if SSH is not on 22
sudo systemctl enable --now firewalld
sudo firewall-cmd --permanent --add-service=http --add-service=https
sudo firewall-cmd --permanent --add-port=7881/tcp --add-port=7882/udp
sudo firewall-cmd --reload
sudo systemctl restart docker
```

Docker must restart after firewalld starts, or containers cannot reach the network.

Check that the ports are open:

```sh
sudo ufw status            # Ubuntu and Debian: "Status: active" and the five ports
sudo firewall-cmd --list-all   # Red Hat family: services ssh http https, ports 7881/tcp 7882/udp
```

Docker bypasses UFW and firewalld for the ports it publishes, so Avintra binds every port except the two voice ports to `127.0.0.1`, where only nginx can reach them.

### Step 7: Start Avintra

Run the deploy script with the release from step 3 (with or without the `v`):

```sh
sudo -H -u deploy /opt/avintra/deploy.sh 0.3.2
```

Before it changes anything, the script checks that no `CHANGE_ME` is left (it lists any it finds) and, on the first run, fills in the generated secrets and lists which settings it set. **Back up `/opt/avintra/.env` as soon as it has done so** (see **Back up** below).

The script then downloads the images, starts the database if it runs on this server, prepares the shared folders, starts every service, and waits until each one answers. The first run takes several minutes. If a service does not answer within three minutes, the script stops with an error; see **Troubleshooting** below.

### Step 8: Sign in

On its first start, Avintra creates the admin user for `ON_PREM_ADMIN_EMAIL` with a random password, which it prints once to its log:

```sh
cd /opt/avintra
docker compose logs accounts-api | grep -E 'Super user|Password:'
```

Open `https://avintra.example.com/`, sign in with that email and password, and change the password right away. Then check that everything works:

- Open Workspace and Studio from the app switcher.
- Send a chat message to an agent.
- Upload a file to a knowledge base and ask a question about it.
- Start a voice call.
- Connect an app integration.

## Upgrade

1. Back up first (see below). Upgrades change the database, and there is no automatic way back.
2. Read the release notes for the new version.
3. Download the new release's deploy script and settings template to `/tmp`. Never download the template to `/opt/avintra/.env` as in step 3: that replaces your settings and secrets, and without the secrets your data cannot be read.

   ```sh
   REF=v0.4.0   # the new release
   B=https://raw.githubusercontent.com/aventisia/avintra/$REF/deploy/docker
   curl -fsSL -o /tmp/deploy.sh $B/deploy.sh
   curl -fsSL -o /tmp/avintra.env.example $B/.env.example
   less /tmp/deploy.sh
   sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh
   ```

4. See what changed in the template since the release you run now. Lines starting with `>` are new or changed in the new release:

   ```sh
   OLD=v$(sudo sed -n 's/^AVINTRA_TAG=//p' /opt/avintra/.env)
   diff <(curl -fsSL https://raw.githubusercontent.com/aventisia/avintra/$OLD/deploy/docker/.env.example) /tmp/avintra.env.example
   ```

   Add each new setting to `/opt/avintra/.env` with `sudo -u deploy nano /opt/avintra/.env`. The deploy script creates secrets only on the first deploy, so if the release notes list a new secret, set its value as they describe.
5. Run the deploy script with the new version, for example `sudo -H -u deploy /opt/avintra/deploy.sh 0.4.0`.

If the new version does not start, the script brings back the previous one automatically. Your data, settings and files are kept.

A successful deploy keeps the images of the last 3 distinct releases or commits in `/opt/avintra/deploy.log` (including the code sandbox image of the deployed release) and removes older Avintra images; images of other software and images a running container uses are never removed. A server with fewer than 3 entries in `deploy.log` before the deploy removes no image. Rolling back to one of those 3 releases downloads nothing; rolling back to an older release downloads its images again.

When the images behind the Corsair tool seeding or a seed folder have not changed since the last successful deploy, the deploy skips that step and lists what it skipped. If a failed deploy started the seeding and rolled back, it clears that record, so the next deploy runs those steps again. To force all of them to run on the next deploy, delete the seed record as `deploy`:

```sh
sudo -H -u deploy rm -f /opt/avintra/.seed-state
```

A database restored from a backup or a seed folder edited by hand is not detected; delete the seed record to repair it.

## Back up

Keep copies of:

- **The database.** On this server:

  ```sh
  cd /opt/avintra
  docker compose exec -T postgres pg_dumpall -U avintra | gzip > avintra-$(date +%F).sql.gz
  ```

  If you changed `POSTGRESQL_USERNAME`, use that name instead of `avintra`. With your own PostgreSQL, use your usual backup.
- **Settings and secrets:** `/opt/avintra/.env`, including the secrets the deploy script generated. Keep a copy off the server. A restored database is unreadable without the same secrets, and they cannot be recovered.
- **Local files:** `/var/www/avintra/files`.
- **Uploaded documents:** your Azure Storage account, through Azure's own backup options.

The database on this server is kept in the Docker volume `avintra_pgdata`. It survives restarts and upgrades, but `docker compose down -v` deletes it.

## Everyday tasks

Run these in `/opt/avintra`:

| Task | Command |
| --- | --- |
| See what is running | `docker compose ps` and `tail deploy.log` |
| Follow a service's log | `docker compose logs -f --tail=200 accounts-api` |
| Apply a changed setting in `.env` | `docker compose up -d` (it recreates the services whose settings changed; `restart` does not reload settings) |
| Restart everything | `docker compose up -d --force-recreate` |
| Stop everything | `docker compose down` (keeps your data) |

Services: `frontend`, `accounts-api`, `workspace-api`, `llmpipeline-api`, `corsair-api`, `livekit`, and `postgres` when the database runs on this server.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| The deploy script stops with "is not answering" | `docker compose ps` for a service that keeps restarting, then its log. Usually a missing or wrong setting |
| Services cannot reach the database | With the default database: `COMPOSE_PROFILES=db` and `POSTGRESQL_HOST=postgres`. With your own PostgreSQL: a host the containers can reach (never `localhost`), `listen_addresses` and `pg_hba.conf` |
| Accounts or Workspace refuses to start because of the edition | Only one of `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` is set. Set both or neither |
| The browser shows 502 Bad Gateway | A service is down (`docker compose ps`) or the nginx site has an error (`sudo nginx -t`). On the Red Hat family, also check that `getsebool httpd_can_network_connect` says `on` |
| Chat answers "AI model isn't configured" | No key for the model's provider: set it as in **AI provider keys** (step 4), then `docker compose up -d`, or add the key as a Vault credential in the space |
| Knowledge base uploads fail | `OPENAI_API_KEY`, which creates the search index. With your own PostgreSQL, the pgvector extension. With Qdrant, `QDRANT_URL` and `QDRANT_API_KEY` |
| Voice calls do not connect | `LIVEKIT_WS_URL` is `wss://` plus your host name plus `/livekit`, the nginx `/livekit/` block is present, and ports 7881/tcp and 7882/udp are open in both firewalls |
| File uploads or downloads fail, or files attached in chat are missing from the code sandbox | `AZURE_BLOB_STORAGE_CONNECTION_STRING` (originals of attached files are stored there for the chat's lifetime and removed when the chat is deleted) |
| A call recording shows "could not be played" and the browser console reports a `media-src` violation | The nginx `Content-Security-Policy` must list your storage account: replace `<storage-account>` in `media-src` with the `AccountName` of `AZURE_BLOB_STORAGE_CONNECTION_STRING`, then `sudo nginx -t` and reload nginx |
| A PowerPoint file in chat shows "Preview not available right now" | `docker compose logs llmpipeline-api workspace-api`. Previews need no setting; they use up to 512 MB of temporary disk and two conversions run at a time, so try again when the server is less busy. Download still works |
| The admin password is lost | Use **Forgot password** on the sign-in page (needs SMTP), or ask another admin to reset it |
| The deploy script says "replace CHANGE_ME in .env first" | Fill in each listed setting (line number and name are shown), then run the script again |
| The deploy script says a setting "is GENERATE_ON_FIRST_DEPLOY on a server that has deployed before" | A secret was reset to the placeholder, for example by downloading the templates again. Put back the value from your backup; the script never creates new secrets once Avintra has data |
| The deploy script warns that it differs from the release | Download and install that release's deploy script again, as in step 3 of [Upgrade](#upgrade) (only the script, never the template) |

## Remove Avintra

Stop Avintra first, then remove only the pieces you want, in any order. Run every command from `/`, as shown: inside `/opt/avintra` Docker Compose looks for `compose.yml`, which does not exist yet if the first deploy failed.

> **Warning:** removing the database, the settings or the files is permanent. [Back up](#back-up) first if you may need them. Documents in your Azure Storage account are never touched.

### Stop Avintra

Removes the containers and their network; the database, settings and files stay. Start it again with the deploy script, as in step 7.

```sh
cd /
sudo docker compose -p avintra down --remove-orphans
```

### Database

Deletes the database that runs on this server. The next deploy starts with an empty one. With your own PostgreSQL, drop its databases there instead.

```sh
cd /
sudo docker volume rm avintra_pgdata
```

### Docker images

Frees disk space; the next deploy downloads them again.

```sh
cd /
sudo docker image ls --format '{{.Repository}}:{{.Tag}}' | grep -E '^(aventisia/avintra-|livekit/livekit-server:|pgvector/pgvector:)' | xargs -r sudo docker image rm
```

### Settings and secrets

Deletes `/opt/avintra/.env`. Without its secrets, a database you keep can never be read again.

```sh
sudo rm -f /opt/avintra/.env
```

### Deploy script, logs and the rest of `/opt/avintra`

Includes the settings above.

```sh
sudo rm -rf /opt/avintra
```

### Files

Deletes uploaded files, skills, integration definitions and downloads.

```sh
sudo rm -rf /var/www/avintra
```

### nginx site

Stops nginx from serving Avintra; nginx itself keeps running.

```sh
sudo rm -f /etc/nginx/conf.d/avintra.conf
sudo nginx -t && sudo systemctl reload nginx
```

### Certificate

Let's Encrypt:

```sh
sudo certbot delete --cert-name avintra.example.com
```

Your own certificate:

```sh
sudo rm -rf /etc/ssl/avintra
```

### Firewall voice ports

Ubuntu and Debian:

```sh
sudo ufw delete allow 7881/tcp
sudo ufw delete allow 7882/udp
```

Red Hat family:

```sh
sudo firewall-cmd --permanent --remove-port=7881/tcp --remove-port=7882/udp
sudo firewall-cmd --reload
```

Keep SSH, 80 and 443 open if anything else on the server uses them.

### The `deploy` user

Also deletes its home folder.

```sh
sudo userdel -r deploy
```

### Docker, nginx and the firewall

They stay installed. Remove them only if nothing else on the server uses them, with your package manager; for Docker, follow the uninstall section of Docker's guide for your Linux.
