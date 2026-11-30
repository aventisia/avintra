# Self-host Avintra with Docker

Run Avintra on a Linux server of your own, using the public Avintra Docker images. Follow the steps in order: each one builds on the previous one.

Run every command on the server. Wherever you see `avintra.example.com`, use your own host name. Where a step differs between Linux families, it gives commands for **Ubuntu and Debian** and for the **Red Hat family** (Red Hat Enterprise Linux, Rocky Linux, AlmaLinux); use the ones for your server.

## What runs where

| Part | Where |
| --- | --- |
| Avintra web apps and services, including voice calls | Docker containers on your server |
| Database | PostgreSQL in a container on the same server, or your own PostgreSQL server |
| Knowledge base search | The same PostgreSQL database (pgvector); Qdrant is optional |
| HTTPS | nginx on the server, with a free Let's Encrypt certificate or your own |
| Uploaded files | Your Azure Storage account |

## Requirements

- A server on x86-64 (amd64) with `sudo` access, running one of:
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

Use the installation from Docker's own package repository, not the `docker.io` or `podman-docker` packages that come with the system. On the Red Hat family, the guide also has you start Docker and enable it at boot; do that step too.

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

Avintra lives in `/opt/avintra` and runs as a user named `deploy`. Uploaded files, default skills, integration definitions and downloads are kept in `/var/www/avintra`. To use another folder, also change `AVINTRA_FILES_ROOT` in `/opt/avintra/.env` (step 4) and the `/files/` path in the nginx configuration (step 5).

```sh
sudo useradd --create-home --shell /bin/bash deploy
sudo usermod -aG docker deploy
sudo install -d -o deploy -g deploy -m 750 /opt/avintra /opt/avintra/env /opt/avintra/logs
sudo mkdir -p /var/www/avintra/files /var/www/avintra/temp-files
```

### Step 3: Download a release

Choose a release from the [Avintra releases](https://github.com/aventisia/avintra/tags), for example `v1.4.0`. Download its deploy script and settings templates:

```sh
REF=v1.4.0   # the release you chose
B=https://raw.githubusercontent.com/aventisia/avintra/$REF/deploy/docker

curl -fsSL -o /tmp/deploy.sh $B/deploy.sh
less /tmp/deploy.sh   # read the script before you install it
sudo install -o root -g root -m 755 /tmp/deploy.sh /opt/avintra/deploy.sh

sudo -u deploy curl -fsSL -o /opt/avintra/.env $B/.env.example
for f in shared accounts-workspace llmpipeline-api corsair-api; do
  sudo -u deploy curl -fsSL -o /opt/avintra/env/$f.env $B/env/$f.env.example
done
sudo chmod 600 /opt/avintra/.env /opt/avintra/env/*.env
```

The script belongs to root, so the `deploy` user cannot change it.

### Step 4: Fill in the settings

Open each file with `sudo -u deploy nano` followed by the file name (on the Red Hat family, install nano first with `sudo dnf install -y nano`, or use `vi`), and replace every `CHANGE_ME`. Put single quotes around any value that contains a `$`. Leave every setting not listed here as it is.

Secrets are created for you. Settings that read `GENERATE_ON_FIRST_DEPLOY` (the sign-in key, the encryption keys, the database password and the voice-call keys) get random values the first time you run the deploy script in step 7, and settings that must match across files get the same value. Leave them as they are. The one exception: if you are moving an existing Avintra installation's data to this server, replace them with that installation's values first, or the data cannot be read.

**`/opt/avintra/.env`**

| Setting | Value |
| --- | --- |
| `LIVEKIT_WS_URL` | `wss://avintra.example.com/livekit` |
| `COMPOSE_PROFILES` | `db` to run the database on this server; empty to use your own PostgreSQL |
| `POSTGRESQL_USERNAME` | Database on this server: a user name such as `avintra`, the same as in `shared.env`. Your own PostgreSQL: leave empty |

**`/opt/avintra/env/shared.env`**

| Setting | Value |
| --- | --- |
| `APP_BASE_URL` | `avintra.example.com`, without `https://` |
| `POSTGRESQL_HOST` | Database on this server: `postgres`. Your own PostgreSQL: its IP address or host name, never `localhost` or `127.0.0.1` |
| `POSTGRESQL_PORT` | `5432`, unless your own PostgreSQL uses another port |
| `POSTGRESQL_USERNAME` | Database on this server: the same user name as in `.env`. Your own PostgreSQL: its user name |
| `POSTGRESQL_PASSWORD` | Database on this server: leave it as it is. Your own PostgreSQL: its password |

If you use your own PostgreSQL, it needs the [pgvector](https://github.com/pgvector/pgvector) extension, must accept connections from Docker's networks (`listen_addresses`, and a `pg_hba.conf` entry for `172.16.0.0/12`), and its user must be allowed to create databases. Avintra creates and upgrades its own databases.

**`/opt/avintra/env/accounts-workspace.env`**

| Setting | Value |
| --- | --- |
| `ON_PREM_ADMIN_EMAIL` | The first admin's email address |
| `AZURE_BLOB_STORAGE_CONNECTION_STRING` | Your Azure Storage connection string |

Optional, by uncommenting the lines:

- `SMTP_*`: your mail server, for invitations and password resets.
- `GOOGLE_OAUTH_*`, `GITHUB_OAUTH_*`, `MICROSOFT_SSO_*`: sign-in with Google, GitHub or Microsoft. Register `https://avintra.example.com/accounts/sso-redirect` as the redirect URL in each OAuth app.

**`/opt/avintra/env/llmpipeline-api.env`**

| Setting | Value |
| --- | --- |
| `ON_PREM_TENANT_ID`, `ON_PREM_INSTANCE_KEY` | See the edition table below |
| `QDRANT_URL`, `QDRANT_API_KEY` | Optional: only if you want Qdrant as a vector store. Knowledge bases use PostgreSQL by default |

**AI provider keys (optional)**

These keys let every space use AI models without adding a key of its own. Uncomment and set the ones for the providers you use:

| Setting | File | Without it |
| --- | --- | --- |
| `OPENAI_API_KEY` | `llmpipeline-api.env` and `accounts-workspace.env` | No OpenAI models, no default chat model (unless `GEMINI_API_KEY` is set), no knowledge base indexing (it uses OpenAI embeddings), no OpenAI voice calls |
| `GEMINI_API_KEY` | `llmpipeline-api.env` and `accounts-workspace.env` | No Google Gemini models or Gemini voice calls |
| `CLAUDE_API_KEY` | `llmpipeline-api.env` | No Anthropic Claude models |
| `OPENROUTER_API_KEY` | `llmpipeline-api.env` | No models through OpenRouter |
| `DEEPINFRA_API_KEY` | `llmpipeline-api.env` | No DeepInfra models |
| `ELEVENLABS_API_KEY` | `llmpipeline-api.env` | No ElevenLabs speech-to-text or text-to-speech |

> **Warning:** with no provider key set, Avintra still starts and everything outside AI works, but chat, agents, knowledge bases and voice calls fail with "The AI model isn't configured" until an admin adds their own provider key as a Vault credential and sets the model to use it. We recommend setting at least `OPENAI_API_KEY`.

When an agent or model is set to use a Vault credential, Avintra uses that key instead of the one in these files.

**Edition**

| Edition | What to set |
| --- | --- |
| Community | Nothing: leave `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` commented out in `accounts-workspace.env` and `llmpipeline-api.env` |
| Commercial or Enterprise | Uncomment and set the same `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` in both files. The server must be able to reach Aventisia over HTTPS, because it checks the licence at startup and once a day |

Avintra refuses to start if only one of the two values is set.

### Step 5: Set up HTTPS with nginx

Install and start nginx.

**Ubuntu and Debian:**

```sh
sudo apt-get install -y nginx
```

**Red Hat family:** also let nginx pass requests to Avintra and serve its files, which SELinux blocks by default.

```sh
sudo dnf install -y nginx
sudo systemctl enable --now nginx
sudo setsebool -P httpd_can_network_connect 1
sudo restorecon -R /var/www/avintra
```

Get a certificate in one of two ways:

- **Free Let's Encrypt certificate.** The server must be reachable from the internet on port 80.

  Ubuntu and Debian:

  ```sh
  sudo apt-get install -y certbot python3-certbot-nginx
  sudo certbot certonly --nginx -d avintra.example.com
  ```

  Red Hat family: certbot comes from the [EPEL](https://docs.fedoraproject.org/en-US/epel/getting-started/) repository. On Rocky Linux and AlmaLinux, `sudo dnf install -y epel-release` turns it on; on Red Hat Enterprise Linux, follow the EPEL guide. Then:

  ```sh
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

Paste the configuration below, then replace `avintra.example.com` with your host name everywhere in the file. With your own certificate, also change the `ssl_certificate` line to `/etc/ssl/avintra/fullchain.pem` and the `ssl_certificate_key` line to `/etc/ssl/avintra/privkey.pem`.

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
    add_header Content-Security-Policy "default-src 'self'; script-src 'self'; style-src 'self' https://fonts.googleapis.com 'unsafe-inline'; img-src 'self' data: blob:; font-src 'self' https://fonts.gstatic.com data:; media-src 'self' blob:; object-src 'none'; frame-ancestors 'none'; base-uri 'self'; frame-src 'self'; connect-src 'self' blob: https://avintra.example.com $avintra_csp_desktop;" always;

    client_max_body_size 100M;
    proxy_http_version 1.1;
    proxy_set_header Host $host;
    proxy_set_header X-Real-IP $remote_addr;
    proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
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
    location /files/binaries/  { proxy_pass http://127.0.0.1:4000/api/binaries/; }
    location ~ ^/workspace/api/vault-credential {
        gzip off;
        rewrite ^/workspace/api/(.*)$ /api/$1 break;
        proxy_pass http://127.0.0.1:4001;
    }
    location /workspace/api/   { proxy_pass http://127.0.0.1:4001/api/; }
    location /llmpipeline/api/ { proxy_pass http://127.0.0.1:4003/api/; }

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

    # Web apps.
    location /accounts/  { proxy_pass http://127.0.0.1:8080; }
    location /workspace/ { proxy_pass http://127.0.0.1:8080; }
    location /studio/    { proxy_pass http://127.0.0.1:8080; }

    # Uploaded files and downloads.
    location /files/ {
        alias /var/www/avintra/files/;
        gzip off;
        send_timeout 300s;
    }
}
```

Do not add any other routes. In particular, never expose port 4006: the integrations service behind it has no sign-in of its own.

Check the configuration and load it:

```sh
sudo nginx -t && sudo systemctl reload nginx
```

Certificate renewal:

- Let's Encrypt: certbot renews the certificate automatically. Check it with `sudo certbot renew --dry-run`.
- Your own certificate: before it expires, replace the two files in `/etc/ssl/avintra/` and run `sudo nginx -t && sudo systemctl reload nginx`.

### Step 6: Configure the firewall

If the server runs its own firewall, open the same ports as your cloud firewall.

**Ubuntu and Debian** (UFW):

```sh
sudo ufw allow OpenSSH
sudo ufw allow 80/tcp
sudo ufw allow 443/tcp
sudo ufw allow 7881/tcp
sudo ufw allow 7882/udp
```

**Red Hat family** (firewalld):

```sh
sudo firewall-cmd --permanent --add-service=ssh --add-service=http --add-service=https
sudo firewall-cmd --permanent --add-port=7881/tcp --add-port=7882/udp
sudo firewall-cmd --reload
```

Docker bypasses UFW and firewalld for the ports it publishes, so Avintra binds every port except the two voice ports to `127.0.0.1`, where only nginx can reach them.

### Step 7: Start Avintra

Run the deploy script with the release from step 3 (with or without the `v`):

```sh
sudo -H -u deploy /opt/avintra/deploy.sh 1.4.0
```

Before it changes anything, the script checks that no `CHANGE_ME` is left (it lists any it finds) and, on the first run, fills in the generated secrets and lists which settings it set. **Back up `/opt/avintra/.env` and `/opt/avintra/env/` as soon as it has done so** (see **Back up** below).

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
3. Download the new release's deploy script as in step 3, with `REF` set to the new release. Compare the new templates with your settings files and add any new settings.
4. Run the deploy script with the new version, for example `sudo -H -u deploy /opt/avintra/deploy.sh 1.5.0`.

If the new version does not start, the script brings back the previous one automatically. Your data, settings and files are kept.

## Back up

Keep copies of:

- **The database.** On this server:

  ```sh
  cd /opt/avintra
  docker compose exec -T postgres pg_dumpall -U avintra | gzip > avintra-$(date +%F).sql.gz
  ```

  Replace `avintra` with your `POSTGRESQL_USERNAME`. With your own PostgreSQL, use your usual backup.
- **Settings and secrets:** `/opt/avintra/.env` and the `/opt/avintra/env/` folder, including the secrets the deploy script generated. Keep a copy off the server. A restored database is unreadable without the same secrets, and they cannot be recovered.
- **Local files:** `/var/www/avintra/files`.
- **Uploaded documents:** your Azure Storage account, through Azure's own backup options.

The database on this server is kept in the Docker volume `avintra_pgdata`. It survives restarts and upgrades, but `docker compose down -v` deletes it.

## Everyday tasks

Run these in `/opt/avintra`:

| Task | Command |
| --- | --- |
| See what is running | `docker compose ps` and `tail deploy.log` |
| Follow a service's log | `docker compose logs -f --tail=200 accounts-api` |
| Apply a changed setting | `docker compose up -d accounts-api` (`restart` does not reload settings) |
| Restart everything | `docker compose up -d --force-recreate` |
| Stop everything | `docker compose down` (keeps your data) |

Services: `frontend`, `accounts-api`, `workspace-api`, `llmpipeline-api`, `corsair-api`, `livekit`, and `postgres` when the database runs on this server.

## Troubleshooting

| Problem | What to check |
| --- | --- |
| The deploy script stops with "is not answering" | `docker compose ps` for a service that keeps restarting, then its log. Usually a missing or wrong setting |
| Services cannot reach the database | `POSTGRESQL_HOST` is `postgres` or a host the containers can reach, never `localhost`. For your own PostgreSQL, check `listen_addresses` and `pg_hba.conf` |
| Accounts or Workspace refuses to start because of the edition | Only one of `ON_PREM_TENANT_ID` and `ON_PREM_INSTANCE_KEY` is set somewhere. Set both or neither, in all three files |
| The browser shows 502 Bad Gateway | A service is down (`docker compose ps`) or the nginx site has an error (`sudo nginx -t`). On the Red Hat family, also check that `getsebool httpd_can_network_connect` says `on` |
| Downloads under `/files/` return 403 on the Red Hat family | SELinux labels: run `sudo restorecon -R /var/www/avintra` |
| Chat answers "AI model isn't configured" | No key for the model's provider: set it as in **AI provider keys** (step 4), then `docker compose up -d llmpipeline-api workspace-api`, or add the key as a Vault credential in the space |
| Knowledge base uploads fail | `OPENAI_API_KEY` in `llmpipeline-api.env`, which creates the search index. With your own PostgreSQL, the pgvector extension. With Qdrant, `QDRANT_URL` and `QDRANT_API_KEY` |
| Voice calls do not connect | `LIVEKIT_WS_URL` is `wss://` plus your host name plus `/livekit`, the nginx `/livekit/` block is present, and ports 7881/tcp and 7882/udp are open in both firewalls |
| File uploads or downloads fail | `AZURE_BLOB_STORAGE_CONNECTION_STRING` in `accounts-workspace.env` |
| The admin password is lost | Use **Forgot password** on the sign-in page (needs SMTP), or ask another admin to reset it |
| The deploy script says "replace CHANGE_ME in these settings first" | Fill in each listed setting (file, line and name are shown), then run the script again |
| The deploy script says a setting "is GENERATE_ON_FIRST_DEPLOY on a server that has deployed before" | A secret was reset to the placeholder, for example by downloading the templates again. Put back the value from your backup; the script never creates new secrets once Avintra has data |
| The deploy script says a setting "differs between the settings files" or "must be the same in .env and env/shared.env" | Make every copy of that setting identical |
| The deploy script warns that it differs from the release | Download that release's deploy script again, as in step 3 |
