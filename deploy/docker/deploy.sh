#!/usr/bin/env bash
# Deploys one avintra release or commit on this server; installed as /opt/avintra/deploy.sh (see HOSTING.md or SELF-HOSTING.md).
#   GitHub Actions: ssh deploy@<host> <full-sha or version>   (forced command; the target arrives in SSH_ORIGINAL_COMMAND)
#   By hand:        sudo -H -u deploy /opt/avintra/deploy.sh <version, e.g. 1.4.0>
#                   sudo -H -u deploy /opt/avintra/deploy.sh <full-sha>
set -euo pipefail

TARGET="${1:-${SSH_ORIGINAL_COMMAND:-}}"
[[ "$TARGET" =~ ^[0-9a-f]{40}$ || "$TARGET" =~ ^v?[0-9]+\.[0-9]+\.[0-9]+$ ]] \
  || { echo "usage: deploy.sh <release version like 1.4.0 | 40-char commit sha>" >&2; exit 2; }
DIR=/opt/avintra
STATE_FILE="$DIR/.seed-state"
cd "$DIR"

exec 9>"$DIR/.deploy.lock"
flock -n 9 || { echo "another deploy is running" >&2; exit 3; }

env_value() { sed -n "s/^$1=\([^[:space:]#]*\).*/\1/p" .env; }
state_value() {
  if [ -f "$STATE_FILE" ]; then
    sed -n "s/^$1=\([^[:space:]#]*\).*/\1/p" "$STATE_FILE" 2>/dev/null || true
  fi
}

image_signal() {
  local layers
  layers="$(docker image inspect --format '{{json .RootFS.Layers}}' "$1" 2>/dev/null)" || return 0
  [ -n "$layers" ] && [ "$layers" != "null" ] || return 0
  printf '%s' "$layers" | sha256sum 2>/dev/null | cut -d' ' -f1 || true
}

signal_unchanged() {
  [ -n "$1" ] && [ "$1" = "$2" ]
}

PLACEHOLDER=GENERATE_ON_FIRST_DEPLOY

require_filled_settings() {
  local key missing
  for key in APP_BASE_URL POSTGRESQL_HOST JWT_SECRET_KEY AES_ENCRYPTION_KEY CORSAIR_KEK; do
    grep -q "^$key=" .env \
      || { echo "$key is missing from .env; every setting now lives there, so merge env/*.env into it (HOSTING.md)" >&2; exit 2; }
  done
  missing="$(grep -nE '^[A-Z0-9_]+=CHANGE_ME' .env | cut -d= -f1 || true)"
  [ -z "$missing" ] || { printf 'replace CHANGE_ME in .env first (line:setting):\n%s\n' "$missing" >&2; exit 2; }
}

require_https_sandbox_url() {
  local url host
  url="$(env_value SANDBOX_API_URL | tail -n 1)"
  case "$url" in
    ""|https://*) return 0 ;;
    http://*)
      host="${url#http://}"
      host="${host%%[/?#]*}"
      host="${host##*@}"
      case "$host" in
        \[*\]*) host="${host%%\]*}]" ;;
        *) host="${host%%:*}" ;;
      esac
      case "$host" in
        localhost|127.0.0.1|sandbox-api|"[::1]") return 0 ;;
      esac
      ;;
  esac
  echo "SANDBOX_API_URL in .env must be https:// unless it is this host or sandbox-api; put the dedicated sandbox server behind a TLS reverse proxy (HOSTING.md, Dedicated sandbox server)" >&2
  exit 2
}

new_secret() {
  case "$1" in
    JWT_SECRET_KEY) openssl rand -base64 64 | tr -d '\n' ;;
    AES_ENCRYPTION_KEY) openssl rand -base64 32 ;;
    AES_INITIALIZATION_VECTOR) openssl rand -base64 16 ;;
    LIVEKIT_API_KEY) echo "API$(openssl rand -hex 8)" ;;
    *) openssl rand -hex 32 ;;
  esac
}

# IMPORTANT NOTE: data is encrypted or signed with these values, so new ones are created only on a server that has never
# deployed, and only in place of the placeholder; real values are never replaced. SANDBOX_API_TOKEN protects no stored data, so it is also filled later.
fill_generated_secrets() {
  local key generated=0
  for key in $(sed -n "s/^\([A-Z0-9_]*\)=$PLACEHOLDER\$/\1/p" .env); do
    [ ! -s deploy.log ] || [ "$key" = SANDBOX_API_TOKEN ] \
      || { echo "$key is $PLACEHOLDER on a server that has deployed before; put back its existing value" >&2; exit 2; }
    sed -i "s|^$key=$PLACEHOLDER\$|$key=$(new_secret "$key")|" .env
    echo "==> generated $key in .env"
    generated=1
  done
  [ "$generated" -eq 0 ] || echo "==> back up $DIR/.env now: without these values the data cannot be read"
}

command -v openssl >/dev/null || { echo "install openssl first" >&2; exit 2; }
require_filled_settings
require_https_sandbox_url
fill_generated_secrets

FILES_ROOT="$(env_value AVINTRA_FILES_ROOT)"
FILES="${FILES_ROOT:-/var/www/aventisia.com}/files"
[[ "$FILES" == /* && -d "$FILES" ]] || { echo "the shared files folder $FILES does not exist (AVINTRA_FILES_ROOT in .env)" >&2; exit 2; }

PREVIOUS_TAG="$(env_value AVINTRA_TAG)"
[ -n "$PREVIOUS_TAG" ] || { echo ".env has no AVINTRA_TAG= line" >&2; exit 2; }
TAG_PREFIX="$(env_value AVINTRA_TAG_PREFIX)"
case "$TAG_PREFIX" in
  '' | uat-) ;;
  *) echo "AVINTRA_TAG_PREFIX must be empty (production) or uat-" >&2; exit 2 ;;
esac
# IMPORTANT NOTE: the exported tag overrides .env, which keeps the last good tag until this deploy succeeds.
# A release deploys the images CI retagged for git tag vX.Y.Z (as X.Y.Z) and that tag's compose files; releases are cut from main only.
if [[ "$TARGET" =~ ^[0-9a-f]{40}$ ]]; then
  SOURCE_REF="$TARGET"
  export AVINTRA_TAG="${TAG_PREFIX}sha-${TARGET:0:7}"
else
  [ -z "$TAG_PREFIX" ] || { echo "release versions are main builds; deploy a commit sha when AVINTRA_TAG_PREFIX is $TAG_PREFIX" >&2; exit 2; }
  SOURCE_REF="refs/tags/v${TARGET#v}"
  export AVINTRA_TAG="${TARGET#v}"
fi
SOURCE_URL="https://raw.githubusercontent.com/aventisia/avintra/${SOURCE_REF}/deploy/docker"
# COMPOSE_FILE in .env adds compose.aventisia.yml on Aventisia's servers. Each file deploys from its .next copy,
# which replaces the running file only once every service answers.
COMPOSE_FILE_LIST="$(env_value COMPOSE_FILE)"
case "${COMPOSE_FILE_LIST:=compose.yml}" in
  compose.yml | compose.yml:compose.aventisia.yml) ;;
  *) echo "COMPOSE_FILE must be empty, compose.yml or compose.yml:compose.aventisia.yml" >&2; exit 2 ;;
esac
IFS=: read -ra live_files <<< "$COMPOSE_FILE_LIST"
next_files=("${live_files[@]/%.yml/.next.yml}")
compose_files=("${next_files[@]}")
changes_started=0
seed_started=0

dc() {
  local file args=()
  for file in "${compose_files[@]}"; do args+=(-f "$file"); done
  docker compose "${args[@]}" "$@"
}

# IMPORTANT NOTE: never pipe compose into grep -q: grep exits at the first match, compose then fails writing to the closed pipe,
# and pipefail reports the service as missing (seen on single-CPU servers).
has_service() {
  local services
  services="$(dc config --services)"
  grep -qx "$1" <<< "$services"
}

# IMPORTANT NOTE: the images run as root, so copies run as the owner of $FILES to keep the shared folder usable by a bare-metal rollback.
FILES_OWNER="$(stat -c %u:%g "$FILES")"

files_run() {
  local service=$1 script=$2
  shift 2
  dc run --rm --no-deps --user "$FILES_OWNER" -v "$FILES:/files" --entrypoint sh "$service" -c "set -e; $script" sh "$@"
}

# IMPORTANT NOTE: the copy lands beside the live folder and is renamed in, so readers never see a partial tree, only a missing one between the two renames.
sync_seed_folder() {
  # shellcheck disable=SC2016
  files_run "$1" '
    mkdir -p "$(dirname "/files/$2")"
    rm -rf "/files/$2.new" "/files/$2.old"
    cp -R "$1" "/files/$2.new"
    if [ -e "/files/$2" ]; then mv "/files/$2" "/files/$2.old"; fi
    mv "/files/$2.new" "/files/$2"
    rm -rf "/files/$2.old"' "$2" "$3"
}

sync_seed_folders() {
  sync_seed_folder corsair-api /seed/corsair-configs configs/Corsair &&
    sync_seed_folder accounts-api /seed/scripts scripts
}

http_answers() {
  local status
  status="$(curl -s -o /dev/null --max-time 5 -w '%{http_code}' "$1" || true)"
  [ "$status" != 000 ] && [ "$status" -lt 500 ]
}

corsair_healthy() {
  dc exec -T corsair-api node -e \
    "fetch('http://127.0.0.1:4006/health').then(r => process.exit(r.ok ? 0 : 1), () => process.exit(1))" 2>/dev/null
}

wait_until() {
  local name=$1
  shift
  for _ in $(seq 1 60); do
    "$@" && return 0
    sleep 3
  done
  echo "$name is not answering" >&2
  return 1
}

sandbox_healthy() {
  dc exec -T sandbox-api python -c \
    "import urllib.request; urllib.request.urlopen('http://127.0.0.1:4007/healthz', timeout=3)" 2>/dev/null
}

wait_for_services() {
  local url urls=(http://127.0.0.1:4000/ http://127.0.0.1:4001/ http://127.0.0.1:4003/health-check
                  http://127.0.0.1:7880/ http://127.0.0.1:8080/)
  # The docs site and Global Admin run only with compose.aventisia.yml.
  if has_service global-admin-api; then
    urls+=(http://127.0.0.1:8081/ http://127.0.0.1:4004/ http://127.0.0.1:8082/)
  fi
  for url in "${urls[@]}"; do
    wait_until "$url" http_answers "$url" || return 1
  done
  wait_until corsair-api corsair_healthy || return 1
  if has_service sandbox-api; then wait_until sandbox-api sandbox_healthy; fi
}

# IMPORTANT NOTE: only this server's Avintra images (by source label or DOCKERHUB_NS/avintra-* repository) are removed, and never with -f while a container uses them.
cleanup_old_images() {
  cleanup_old_images_on docker
  local socket
  if socket="$(sandbox_docker_socket)" && [ -n "$socket" ]; then
    cleanup_old_images_on sandbox_docker
  fi
}

cleanup_old_images_on() {
  local docker_cmd=$1 i line target tag ref image_id images tagged_images ns removed=0 kept label
  local -a entries=() seen=() targets=() keep_tags=()
  mapfile -t entries < deploy.log || {
    echo "WARNING: could not read deploy.log; skipping image cleanup" >&2
    return 0
  }
  # IMPORTANT NOTE: the current target is appended before cleanup, so this threshold counts entries from before this deploy.
  if [ "${#entries[@]}" -lt 4 ]; then
    echo "==> keeping all images: fewer than 3 entries in deploy.log before this deploy"
    return 0
  fi
  for ((i = ${#entries[@]} - 1; i >= 0; i--)); do
    line="${entries[$i]}"
    target="${line##* }"
    [ -n "$target" ] || continue
    case " ${seen[*]-} " in *" $target "*) continue ;; esac
    seen+=("$target")
    targets+=("$target")
    [ "${#targets[@]}" -eq 3 ] && break
  done
  for target in "${targets[@]}"; do
    if [[ "$target" =~ ^[0-9a-f]{40}$ ]]; then
      tag="${TAG_PREFIX}sha-${target:0:7}"
    else
      tag="${target#v}"
    fi
    keep_tags+=("$tag" "app-$tag" "api-$tag")
  done
  echo "==> keeping images for the last 3 deploy targets: ${targets[*]}"
  images="$("$docker_cmd" image ls --no-trunc \
    --filter "label=org.opencontainers.image.source=https://github.com/aventisia/avintra" \
    --format '{{.ID}} {{.Repository}}:{{.Tag}}')" || {
    echo "WARNING: could not list Avintra images; skipping image cleanup" >&2
    return 0
  }
  ns="${HUB_NS:-}"
  if [ -n "$ns" ]; then
    tagged_images="$("$docker_cmd" image ls --no-trunc \
      --filter "reference=${ns}/avintra-*" \
      --format '{{.ID}} {{.Repository}}:{{.Tag}}')" || {
      echo "WARNING: could not list Avintra images; skipping image cleanup" >&2
      return 0
    }
    images="$(printf '%s\n%s\n' "$images" "$tagged_images" | sort -u)"
  fi
  while IFS=' ' read -r image_id ref; do
    [ -n "$image_id" ] || continue
    label="$ref"
    if [ "$ref" = "<none>:<none>" ]; then
      target="$image_id"
      label="$image_id"
    else
      tag="${ref##*:}"
      kept=0
      for target in "${keep_tags[@]}"; do
        if [ "$target" = "$tag" ]; then kept=1; break; fi
      done
      [ "$kept" -eq 1 ] && continue
      target="$ref"
    fi
    if "$docker_cmd" image rm "$target" >/dev/null 2>&1; then
      echo "==> removed image reference $label"
      removed=$((removed + 1))
    else
      echo "WARNING: keeping image $label (in use or could not be removed)" >&2
    fi
  done <<< "$images"
  echo "==> removed $removed old Avintra image reference(s)"
}

# IMPORTANT NOTE: Corsair migrations are not reverted, so the restored release runs against the newer schema; safe while migrations only add.
roll_back() {
  if [ "$seed_started" -eq 1 ]; then
    # IMPORTANT NOTE: seeding writes to the database and is not reverted; clear the record so the next deploy seeds again.
    rm -f "$STATE_FILE" "$STATE_FILE.tmp"
  fi
  if [ ! -f compose.yml ]; then
    echo "no previous release to restore; the new containers are left running (see them: cd $DIR && docker compose $(printf -- '-f %s ' "${next_files[@]}")ps)" >&2
    return 0
  fi
  echo "==> restoring $PREVIOUS_TAG" >&2
  export AVINTRA_TAG="$PREVIOUS_TAG"
  local file
  compose_files=()
  for file in "${live_files[@]}"; do [ ! -f "$file" ] || compose_files+=("$file"); done
  sync_seed_folders && dc up -d --remove-orphans
}

on_exit() {
  local status=$?
  set +e
  if [ "$status" -ne 0 ] && [ "$changes_started" -eq 1 ]; then
    roll_back || { echo "rollback failed; check docker compose ps" >&2; dc ps; }
  fi
  exit "$status"
}
trap on_exit EXIT

echo "==> $AVINTRA_TAG: fetching ${live_files[*]} and deploy.sh"
for i in "${!live_files[@]}"; do
  curl -fsSL -o "${next_files[$i]}" "$SOURCE_URL/${live_files[$i]}"
done
curl -fsSL -o deploy.next.sh "$SOURCE_URL/deploy.sh"
cmp -s deploy.next.sh "${BASH_SOURCE[0]}" \
  || echo "WARNING: this deploy.sh differs from the one at $TARGET; reinstall it (deploy/docker/HOSTING.md or SELF-HOSTING.md)" >&2
rm -f deploy.next.sh

echo "==> pulling (waits up to 20 min for CI to finish pushing)"
for i in $(seq 1 40); do
  dc pull --quiet && break
  [ "$i" -eq 40 ] && { echo "images for $AVINTRA_TAG not found" >&2; exit 4; }
  sleep 30
done

sandbox_docker_socket() {
  local socket
  socket="$(env_value SANDBOX_DOCKER_SOCKET)"
  if [ -n "$socket" ] && [ "$socket" != /var/run/docker.sock ]; then
    printf '%s\n' "$socket"
  fi
}

sandbox_docker() {
  local socket
  socket="$(sandbox_docker_socket)"
  if [ -n "$socket" ]; then
    DOCKER_HOST="unix://$socket" docker "$@"
  else
    docker "$@"
  fi
}

prepare_sandbox() {
  local ns docker_gid socket proxy_url old_containers
  ns="$(env_value DOCKERHUB_NS)"
  grep -q '^SANDBOX_API_TOKEN=.' .env || {
    sed -i '/^SANDBOX_API_TOKEN=$/d' .env
    printf '\nSANDBOX_API_TOKEN=%s\n' "$(new_secret SANDBOX_API_TOKEN)" >> .env
    echo "==> generated SANDBOX_API_TOKEN in .env"
  }
  grep -q '^DOCKER_GID=' .env || {
    docker_gid="$(getent group docker | cut -d: -f3)"
    [ -n "$docker_gid" ] || { echo "the code sandbox needs the docker group on this host" >&2; exit 2; }
    printf '\nDOCKER_GID=%s\n' "$docker_gid" >> .env
  }
  if socket="$(sandbox_docker_socket)" && [ -n "$socket" ]; then
    [ -S "$socket" ] || { echo "the dedicated sandbox Docker socket $socket is missing (HOSTING.md, Dedicated Docker service)" >&2; exit 2; }
    systemctl is-active --quiet avintra-sandbox-dockerd \
      || { echo "the dedicated sandbox Docker service avintra-sandbox-dockerd is not running (HOSTING.md, Dedicated Docker service)" >&2; exit 2; }
    sandbox_docker version --format '{{.Server.Version}}' >/dev/null \
      || { echo "the dedicated sandbox Docker service is not answering on $socket" >&2; exit 2; }
    if [ "$(env_value SANDBOX_RUNTIME)" != runc ] \
      && ! sandbox_docker info --format '{{json .Runtimes}}' | grep -q '"runsc"'; then
      echo "the dedicated sandbox Docker service has no runsc runtime (HOSTING.md, Dedicated Docker service)" >&2; exit 2
    fi
    if has_service sandbox-egress; then
      echo "with SANDBOX_DOCKER_SOCKET set, remove sandbox-egress from COMPOSE_PROFILES; deploy.sh runs the proxy on the sandbox daemon when SANDBOX_PROXY_URL is set" >&2; exit 2
    fi
    # IMPORTANT NOTE: switching from the shared service leaves sandbox containers and the bridge on the platform daemon;
    # they are disposable (#885) and the dedicated daemon cannot create the same bridge while they exist.
    old_containers="$(docker ps -aq --filter label=avintra.sandbox=1 || true)"
    [ -z "$old_containers" ] || docker rm -f $old_containers >/dev/null
    old_containers="$(docker ps -aq --filter label=com.docker.compose.service=sandbox-egress || true)"
    [ -z "$old_containers" ] || docker rm -f $old_containers >/dev/null
    if docker network inspect avintra-sandbox-net >/dev/null 2>&1; then
      docker network rm avintra-sandbox-net >/dev/null 2>&1 || true
    fi
  fi
  echo "==> pulling the sandbox image"
  sandbox_docker pull --quiet "${ns:-aventisia}/avintra-sandbox:$AVINTRA_TAG" >/dev/null
  if [ -n "${socket:-}" ] || has_service sandbox-egress; then
    mkdir -p sandbox
    for file in squid.conf allowlist.txt iptables-sandbox.sh avintra-sandbox-firewall.service avintra-sandbox-dockerd.service daemon.json; do
      curl -fsSL -o "sandbox/$file" "$SOURCE_URL/sandbox/$file"
    done
    chmod +x sandbox/iptables-sandbox.sh
  fi
  if [ -n "${socket:-}" ]; then
    proxy_url="$(env_value SANDBOX_PROXY_URL)"
    if [ -n "$proxy_url" ]; then
      systemctl is-active --quiet avintra-sandbox-firewall \
        || { echo "the sandbox proxy needs the avintra-sandbox-firewall unit running first (HOSTING.md, Allow package installs)" >&2; exit 2; }
      sandbox_docker network inspect avintra-sandbox-net >/dev/null 2>&1 || \
        sandbox_docker network create --driver bridge --internal \
          --opt com.docker.network.bridge.name=br-avsandbox \
          --opt com.docker.network.bridge.enable_icc=false \
          --subnet 172.29.250.0/24 avintra-sandbox-net >/dev/null
      sandbox_docker pull --quiet ubuntu/squid:6.6-24.04_edge >/dev/null
      sandbox_docker rm -f avintra-sandbox-egress >/dev/null 2>&1 || true
      sandbox_docker run -d --name avintra-sandbox-egress --restart unless-stopped \
        --user 13:13 --read-only --cap-drop ALL --security-opt no-new-privileges:true \
        --tmpfs /var/log/squid:uid=13,gid=13,size=32m --tmpfs /var/spool/squid:uid=13,gid=13,size=16m --tmpfs /run:uid=13,gid=13,size=1m \
        -v "$DIR/sandbox/squid.conf:/etc/squid/squid.conf:ro" \
        -v "$DIR/sandbox/allowlist.txt:/etc/squid/allowlist.txt:ro" \
        ubuntu/squid:6.6-24.04_edge >/dev/null
      sandbox_docker network connect --ip 172.29.250.2 avintra-sandbox-net avintra-sandbox-egress
    fi
  elif has_service sandbox-egress; then
    systemctl is-active --quiet avintra-sandbox-firewall \
      || { echo "sandbox-egress needs the avintra-sandbox-firewall unit running first (HOSTING.md, Allow package installs)" >&2; exit 2; }
  fi
}
if has_service sandbox-api; then prepare_sandbox; fi

HUB_NS="$(env_value DOCKERHUB_NS)"
SIGNAL_CORSAIR="$(image_signal "${HUB_NS}/avintra-corsair-api:${AVINTRA_TAG}")"
SIGNAL_WORKSPACE="$(image_signal "${HUB_NS}/avintra-workspace-api:${AVINTRA_TAG}")"
SIGNAL_ACCOUNTS="$(image_signal "${HUB_NS}/avintra-accounts-api:${AVINTRA_TAG}")"
STATE_CORSAIR="$(state_value corsair)"
STATE_WORKSPACE="$(state_value workspace)"
STATE_ACCOUNTS="$(state_value accounts)"
SEED_CORSAIR=1
if signal_unchanged "$SIGNAL_CORSAIR" "$STATE_CORSAIR" && signal_unchanged "$SIGNAL_WORKSPACE" "$STATE_WORKSPACE"; then
  SEED_CORSAIR=0
fi
SYNC_CORSAIR_CONFIGS=1
if signal_unchanged "$SIGNAL_CORSAIR" "$STATE_CORSAIR"; then
  SYNC_CORSAIR_CONFIGS=0
fi
SYNC_RUNNER_SCRIPT=1
if signal_unchanged "$SIGNAL_ACCOUNTS" "$STATE_ACCOUNTS"; then
  SYNC_RUNNER_SCRIPT=0
fi

changes_started=1
if [ "$SYNC_CORSAIR_CONFIGS" -eq 1 ] || [ "$SYNC_RUNNER_SCRIPT" -eq 1 ]; then
  echo "==> syncing seed folders into $FILES"
fi
if [ "$SYNC_CORSAIR_CONFIGS" -eq 1 ]; then
  sync_seed_folder corsair-api /seed/corsair-configs configs/Corsair
else
  echo "==> skipping Corsair configs copy: Corsair API image unchanged"
fi
if [ "$SYNC_RUNNER_SCRIPT" -eq 1 ]; then
  sync_seed_folder accounts-api /seed/scripts scripts
else
  echo "==> skipping Runner App install script copy: Accounts API image unchanged"
fi

if has_service postgres; then
  echo "==> starting the bundled Postgres"
  dc up -d --wait postgres
fi

echo "==> Corsair migrate"
dc run --rm --no-deps corsair-api node dist/migrate.js

echo "==> starting"
dc up -d --remove-orphans

echo "==> waiting for every service to answer (up to 3 min each)"
wait_for_services || { dc ps; exit 5; }

if [ "$SEED_CORSAIR" -eq 1 ]; then
  # IMPORTANT NOTE: the seed writes to the Workspace database, whose tables exist only once Workspace API has migrated, so it runs after the stack is up.
  seed_started=1
  echo "==> Corsair seed"
  dc run --rm --no-deps corsair-api node dist/seed-corsair-tools.js
else
  echo "==> skipping Corsair seed: Corsair API and Workspace API images unchanged"
fi

for i in "${!live_files[@]}"; do
  mv "${next_files[$i]}" "${live_files[$i]}"
done
sed -i "s/^AVINTRA_TAG=.*/AVINTRA_TAG=${AVINTRA_TAG}/" .env
changes_started=0
echo "$(date -Is) $TARGET" >> deploy.log
cleanup_old_images
printf 'corsair=%s\nworkspace=%s\naccounts=%s\n' \
  "$SIGNAL_CORSAIR" "$SIGNAL_WORKSPACE" "$SIGNAL_ACCOUNTS" > "$STATE_FILE.tmp"
mv "$STATE_FILE.tmp" "$STATE_FILE"
echo "==> deployed $AVINTRA_TAG"
