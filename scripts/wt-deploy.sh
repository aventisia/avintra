#!/usr/bin/env bash
# wt-deploy: look at a worktree's change in the browser without running its full dev stack.
#
# Slot 0 is the baseline: the main checkout on the main branch, built in release mode and always running at https://local-avintra.aventisia.com
# on its own ports (4000, 4001, 4003, 4006) and databases. Keep that checkout read-only, and never `dekit up` in it while the baseline runs.
# Slots 1-50 (the worktrees that exist) are overlays: a worktree runs only the services it changed; every other service port of the
# slot is an idle systemd socket that forwards to slot 0, and every web app is a symlink to slot 0's build.
# Open https://wt<N>-avintra.aventisia.com after `deploy`.
#
# Usage (run inside a worktree named wt-<N>, or pass --slot N):
#   wt-deploy.sh                                in a terminal: a menu that explains each action, asks for its services, and shows each step
#   wt-deploy.sh setup                          web root, SELinux label, nginx vhosts and hosts entries for the baseline and every existing worktree (uses sudo; rerun after create-worktree.sh)
#   wt-deploy.sh deploy <service...>            build and run these services for this slot
#   wt-deploy.sh reset [service...]             back to the baseline for these services (default: all)
#   wt-deploy.sh status [slot]                  what each slot overrides
#   wt-deploy.sh logs <service> [journalctl args]
#   wt-deploy.sh baseline [--ref <ref>]         fast-forward the main checkout to origin/main (or detach it at a ref) and rebuild everything
#   wt-deploy.sh units                          rewrite every slot's systemd units and restart the running ones
#   wt-deploy.sh vhost <slot>                   print the nginx server block for a slot
# Services: accounts workspace studio (web apps), accounts-api workspace-api llmpipeline corsair sandbox-api.
# Groups: web (the three web apps), dotnet (both .NET APIs), all.
# scripts/wt-live.sh serves a slot's web app from its Vite dev server instead of the build; the vhost printed here follows its port files.
#
# Databases: the four backends share data (sessions, tenants, vault credentials), so a slot's backends all use one set of databases.
#   Branch adds no migration: the backends you deploy run against the baseline's databases, and the rest keep forwarding to the baseline.
#   Branch adds a migration (a new file under a Migrations/ folder, or a change to corsair's migration.sql / migrate.ts): all four backends are
#   deployed together on the slot's own WT<N>_* databases, so the migration never touches the baseline's data.
#
# Code sandbox: sandbox-api has no database. It runs sandboxes in the machine's one Docker daemon, and the baseline serves every slot. A slot's
#   llmpipeline always calls its own sandbox port, which forwards to the baseline until the slot deploys sandbox-api itself, built into the
#   slot's own sandbox image tag (avintra-sandbox:wt<N>) so the baseline's image is never replaced.

set -euo pipefail

BASELINE=0
MAX_SLOT=50
WEB_SERVICES=(accounts workspace studio)
BACKEND_SERVICES=(accounts-api workspace-api llmpipeline corsair sandbox-api)
DATABASE_SERVICES=(accounts-api workspace-api llmpipeline corsair)
SANDBOX_IMAGE_DEFAULT=avintra-sandbox:dev
ALL_SERVICES=("${WEB_SERVICES[@]}" "${BACKEND_SERVICES[@]}")

WEB_ROOT="${AVINTRA_WEB:-/srv/avintra-web}"
UNIT_DIR="$HOME/.config/systemd/user"

[ "$(id -u)" -ne 0 ] || { printf 'wt-deploy: run as your own user, not with sudo; the script calls sudo where it needs it\n' >&2; exit 1; }

C_BOLD="" C_TITLE="" C_ACTIVE="" C_OK="" C_ERR="" C_DIM="" C_RESET=""
CAN_REDRAW=0
if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then
  CAN_REDRAW=1
  if [ -z "${NO_COLOR:-}" ]; then
    C_BOLD=$'\033[1m' C_TITLE=$'\033[1;32m' C_ACTIVE=$'\033[1;36m' C_OK=$'\033[32m' C_ERR=$'\033[31m' C_DIM=$'\033[2m' C_RESET=$'\033[0m'
  fi
fi

die() { printf '%swt-deploy: %s%s\n' "$C_ERR" "$*" "$C_RESET" >&2; exit 1; }
say() { printf '  %s->%s %s\n' "$C_ACTIVE" "$C_RESET" "$*"; }
ok() { printf '  %s✓%s %s\n' "$C_OK" "$C_RESET" "$*"; }
section() { printf '\n%s%s%s\n' "$C_TITLE" "$*" "$C_RESET"; }
usage() { sed -n '2,/^$/p' "$0"; }

STEP=0 STEP_TOTAL=0 STEP_TITLE="" STEP_START=0
duration() { local s=$((SECONDS - $1)); if [ "$s" -ge 60 ]; then printf '%dm %02ds' $((s / 60)) $((s % 60)); else printf '%ds' "$s"; fi; }
steps_begin() { STEP=0; STEP_TOTAL="$1"; trap report_failed_step EXIT; }
step() { STEP=$((STEP + 1)); STEP_TITLE="$*"; STEP_START=$SECONDS; printf '\n%s[%d/%d]%s %s%s%s\n' "$C_TITLE" "$STEP" "$STEP_TOTAL" "$C_RESET" "$C_BOLD" "$*" "$C_RESET"; }
step_done() { ok "$* $C_DIM($(duration "$STEP_START"))$C_RESET"; STEP_TITLE=""; }
report_failed_step() {
  local rc=$?
  [ "$rc" = 0 ] || [ -z "$STEP_TITLE" ] || printf '\n  %s✗ step %d/%d failed: %s%s\n' "$C_ERR" "$STEP" "$STEP_TOTAL" "$STEP_TITLE" "$C_RESET" >&2
}
sctl() { systemctl --user "$@"; }

MAIN="$(dirname "$(git -C "$(dirname "${BASH_SOURCE[0]}")" rev-parse --path-format=absolute --git-common-dir)")"
WT_BASE="$(dirname "$MAIN")/$(basename "$MAIN")-wt"
RUN_ROOT="${AVINTRA_RUN:-$(dirname "$MAIN")/$(basename "$MAIN")-run}"
BUILD_LOCK="$RUN_ROOT/.build.lock"

port_of() { # slot service -> port
  local base=$(($1 * 1000 + 400))
  [ "$1" != "$BASELINE" ] || base=4000
  case "$2" in
    accounts-api) echo "$base" ;;
    workspace-api) echo $((base + 1)) ;;
    llmpipeline) echo $((base + 3)) ;;
    corsair) echo $((base + 6)) ;;
    sandbox-api) echo $((base + 7)) ;;
    *) die "no port for $2" ;;
  esac
}

src_of() { if [ "$1" = "$BASELINE" ]; then echo "$MAIN"; else echo "$WT_BASE/wt-$1"; fi; }
host_of() { if [ "$1" = "$BASELINE" ]; then issuer_host; else echo "wt$1-avintra.aventisia.com"; fi; }
vhost_file() { if [ "$1" = "$BASELINE" ]; then echo /etc/nginx/conf.d/avplatform-main.conf; else echo "/etc/nginx/conf.d/avplatform-wt$1.conf"; fi; }
db_mode_file() { echo "$RUN_ROOT/slot$1/db-mode"; }
db_mode_of() { # slot -> own (WT<N>_* databases) | baseline (the baseline's databases)
  if [ "$1" = "$BASELINE" ]; then echo own
  elif [ -f "$(db_mode_file "$1")" ]; then cat "$(db_mode_file "$1")"
  elif [ -n "$(active_backends "$1")" ]; then echo own
  else echo baseline; fi
}
baseline_db() { # env key -> the baseline's database name
  local v
  v="$(sed -n "s/^$1=//p" "$(src_of "$BASELINE")/apis/WorcBackend-legacy/AccountsAPIs/.env.local" | tail -1)"
  [ -n "$v" ] || case "$1" in
    POSTGRESQL_ACCOUNTS_DB_NAME) v=AccountsDb ;;
    POSTGRESQL_WORKSPACE_DB_NAME) v=WorkspaceDb ;;
    POSTGRESQL_DATABASE) v=CorsairDb ;;
    *) die "no default database for $1" ;;
  esac
  echo "$v"
}
DB_KEYS=(POSTGRESQL_ACCOUNTS_DB_NAME POSTGRESQL_WORKSPACE_DB_NAME POSTGRESQL_DATABASE)
db_pin_lines() { # slot -> Environment= lines that point a backend at the baseline's databases
  local k
  [ "$1" != "$BASELINE" ] && [ "$(db_mode_of "$1")" = baseline ] || return 0
  for k in "${DB_KEYS[@]}"; do echo "Environment=$k=$(baseline_db "$k")"; done
}
branch_has_migrations() { # src
  local base files
  base="$(git -C "$1" merge-base origin/main HEAD)" || die "no merge base with origin/main in $1"
  files="$({ git -C "$1" diff --name-only "$base"; git -C "$1" ls-files --others --exclude-standard; } | sort -u)"
  [ -n "$(grep -E '^apis/WorcBackend-legacy/[^/]+/(.+/)?Migrations/|^apis/corsair/(migration\.sql|src/migrate\.ts)$' <<<"$files" || true)" ]
}
live_port() { cat "$(src_of "$1")/local-logs/live/$2.port" 2>/dev/null || true; } # slot app -> dev server port set by wt-live.sh
note_live() { # slot
  local s
  for s in "${WEB_SERVICES[@]}"; do
    [ -z "$(live_port "$1" "$s")" ] || say "slot $1 serves $s from its live dev server, not the build; 'scripts/wt-live.sh off $s' ends that"
  done
}
existing_slots() { local n; for n in $(seq "$BASELINE" "$MAX_SLOT"); do [ ! -d "$(src_of "$n")" ] || echo "$n"; done; }

# IMPORTANT NOTE: JWT issuer and audience are https://$APP_BASE_URL, so every slot's services must share the baseline's value or a token from one slot is rejected by another.
# IMPORTANT NOTE: ASP.NET host filtering and CORS accept only APP_BASE_URL's host, so a baseline API serving wt<N> hosts must list every slot host.
slot_hosts() { local n out=(); for n in $(seq 1 "$MAX_SLOT"); do out+=("${2:-}wt$n-avintra.aventisia.com"); done; local IFS="$1"; echo "${out[*]}"; }
issuer_host() { sed -n 's/^APP_BASE_URL=//p' "$(src_of "$BASELINE")/apis/WorcBackend-legacy/AccountsAPIs/.env.local" | tail -1; }
is_web() { [[ " ${WEB_SERVICES[*]} " == *" $1 "* ]]; }
uses_database() { [[ " ${DATABASE_SERVICES[*]} " == *" $1 "* ]]; }

DOCKER_SOCK=/var/run/docker.sock
# IMPORTANT NOTE: sandbox-api removes every sandbox container of its Docker daemon when it starts, so two instances on one machine remove each other's sandboxes.
# IMPORTANT NOTE: Podman is not an option: it rejects the uid= option of the sandbox's tmpfs workspace mount.
# IMPORTANT NOTE: a login session or systemd user manager started before the user joined the docker group lacks it, so Docker is reached through `sg docker`.
sandbox_docker() { # docker arguments
  if [ -w "$DOCKER_SOCK" ]; then docker -H "unix://$DOCKER_SOCK" "$@"
  elif id -nG "$USER" | grep -qw docker; then sg docker -c "docker -H unix://$DOCKER_SOCK $(printf '%q ' "$@")"
  else return 1; fi
}
sandbox_image() { # slot -> the sandbox image tag the slot's sandbox-api runs
  local image
  if [ "$1" != "$BASELINE" ]; then echo "avintra-sandbox:wt$1"; return; fi
  image="$(sed -n 's/^SANDBOX_IMAGE=//p' "$(src_of "$BASELINE")/apis/sandbox/.env.local" 2>/dev/null | tail -1)"
  echo "${image:-$SANDBOX_IMAGE_DEFAULT}"
}
unit_name() { echo "avintra-$1-$2"; } # slot service

expand_services() {
  local out=() s
  for s in "$@"; do
    case "$s" in
      all) out+=("${ALL_SERVICES[@]}") ;;
      web) out+=("${WEB_SERVICES[@]}") ;;
      dotnet) out+=(accounts-api workspace-api) ;;
      *) [[ " ${ALL_SERVICES[*]} " == *" $s "* ]] || die "unknown service '$s' (${ALL_SERVICES[*]}, web, dotnet, all)"
         out+=("$s") ;;
    esac
  done
  printf '%s\n' "${out[@]}" | awk '!seen[$0]++'
}

detect_slot() {
  [ -n "${SLOT:-}" ] && return 0
  local top
  top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
  [ "$top" != "$MAIN" ] || { SLOT="$BASELINE"; return 0; }
  [[ "$(basename "$top")" =~ ^wt-([0-9]+)$ ]] || die "not inside a wt-<N> worktree; pass --slot N"
  SLOT="${BASH_REMATCH[1]}"
}

check_slot() {
  [[ "$1" =~ ^[0-9]+$ ]] && [ "$1" -ge "$BASELINE" ] && [ "$1" -le "$MAX_SLOT" ] || die "slot '$1' is not a number from $BASELINE to $MAX_SLOT"
  [ -d "$(src_of "$1")" ] || die "worktree $(src_of "$1") is missing; run scripts/create-worktree.sh $1"
}

# ---------------------------------------------------------------------------
# Units
# ---------------------------------------------------------------------------
write_if_changed() { # path ; content on stdin
  local tmp
  tmp="$(mktemp)"; cat >"$tmp"
  if [ -f "$1" ] && cmp -s "$tmp" "$1"; then rm -f "$tmp"; return 1; fi
  mkdir -p "$(dirname "$1")"; mv "$tmp" "$1"; return 0
}

write_real_unit() { # slot service
  local n="$1" s="$2" src name exec wd extra="" issuer pins
  src="$(src_of "$n")"; name="$(unit_name "$n" "$s")"; issuer="$(issuer_host)"
  [ -n "$issuer" ] || die "no APP_BASE_URL in slot $BASELINE's AccountsAPIs/.env.local"
  case "$s" in
    accounts-api|workspace-api)
      wd="$RUN_ROOT/slot$n/$s/bin"
      exec="$(command -v dotnet) $( [ "$s" = accounts-api ] && echo AccountsAPIs.dll || echo WorkspaceAPIs.dll )"
      extra="Environment=\"EXTRA_ALLOWED_HOSTS=$(slot_hosts ';')\""$'\n'"Environment=\"EXTRA_CORS_ORIGINS=$(slot_hosts ';' https://)\""$'\n'"Environment=ASPNETCORE_ENVIRONMENT=Localhost"$'\n'"Environment=DOTNET_gcServer=0"$'\n'"Environment=DOTNET_GCHeapHardLimitPercent=25" ;;
    llmpipeline)
      wd="$src/apis/llmpipeline"
      # IMPORTANT NOTE: the app reloads .env.local with override=True at import; the wrapper re-applies the values pinned in this unit afterwards.
      exec="$wd/venv/bin/python -c \"import os, dotenv, uvicorn; K=('APP_BASE_URL','ACCOUNTS_API_URL','WORKSPACE_API_URL','SANDBOX_API_URL','UVICORN_PORT','POSTGRESQL_ACCOUNTS_DB_NAME','POSTGRESQL_WORKSPACE_DB_NAME','POSTGRESQL_DATABASE'); P={k: os.environ[k] for k in K if k in os.environ}; L=dotenv.load_dotenv; dotenv.load_dotenv=lambda *a, **k: (L(*a, **k), os.environ.update(P))[0]; uvicorn.run('app.main:app', port=int(os.environ['UVICORN_PORT']))\""
      extra="Environment=ENV=local"$'\n'"Environment=UVICORN_PORT=$(port_of "$n" llmpipeline)"$'\n'"Environment=APP_BASE_URL=$issuer"$'\n'"Environment=ACCOUNTS_API_URL=http://localhost:$(port_of "$n" accounts-api)/api"$'\n'"Environment=WORKSPACE_API_URL=http://localhost:$(port_of "$n" workspace-api)/api"$'\n'"Environment=SANDBOX_API_URL=http://localhost:$(port_of "$n" sandbox-api)"
      pins="$(db_pin_lines "$n")"; [ -z "$pins" ] || extra+=$'\n'"$pins" ;;
    sandbox-api)
      # IMPORTANT NOTE: the app's .env.local overrides the OS environment, so the slot's image tag goes into a copy of it in the run directory.
      wd="$RUN_ROOT/slot$n/sandbox-api"
      exec="/usr/bin/sg docker -c \"exec $src/apis/sandbox/venv/bin/python -m uvicorn app.main_ee:create_app --factory --app-dir $src/apis/sandbox --host 127.0.0.1 --port $(port_of "$n" sandbox-api)\""
      extra="Environment=ENV=local"
      write_sandbox_env "$n" ;;
    corsair)
      wd="$src/apis/corsair"
      extra="Environment=APP_BASE_URL=$issuer"$'\n'"Environment=WORKSPACE_API_BASE_URL=http://localhost:$(port_of "$n" workspace-api)"
      pins="$(db_pin_lines "$n")"; [ -z "$pins" ] || extra+=$'\n'"$pins"
      exec="/bin/sh -c '$(command -v node) dist/migrate.js && exec $(command -v node) dist/main.js'" ;;
  esac
  write_if_changed "$UNIT_DIR/$name.service" <<EOF || true
[Unit]
Description=Avintra slot $n $s
Conflicts=$name-fwd.socket $name-fwd.service
After=network.target

[Service]
WorkingDirectory=$wd
ExecStart=$exec
$extra
Environment=PATH=$(dirname "$(command -v node)"):/usr/local/bin:/usr/bin:/bin
Restart=on-failure
RestartSec=3
Nice=5

[Install]
WantedBy=default.target
EOF
}

write_forwarder_units() { # slot service (slots other than the baseline)
  local n="$1" s="$2" name p b
  name="$(unit_name "$n" "$s")"; p="$(port_of "$n" "$s")"; b="$(port_of "$BASELINE" "$s")"
  write_if_changed "$UNIT_DIR/$name-fwd.socket" <<EOF || true
[Unit]
Description=Avintra slot $n $s forwarder to the baseline
Conflicts=$name.service

[Socket]
ListenStream=127.0.0.1:$p
ListenStream=[::1]:$p
FreeBind=true

[Install]
WantedBy=sockets.target
EOF
  write_if_changed "$UNIT_DIR/$name-fwd.service" <<EOF || true
[Unit]
Description=Avintra slot $n $s forwarder to the baseline
Requires=$name-fwd.socket
After=$name-fwd.socket

[Service]
ExecStart=/usr/lib/systemd/systemd-socket-proxyd --exit-idle-time=10min 127.0.0.1:$b
EOF
}

write_azurite_unit() {
  write_if_changed "$UNIT_DIR/avintra-azurite.service" <<EOF || true
[Unit]
Description=Azurite shared by every Avintra slot

[Service]
WorkingDirectory=$(src_of "$BASELINE")
ExecStart=$(command -v node) scripts/azurite.mjs
Environment=PATH=$(dirname "$(command -v node)"):/usr/local/bin:/usr/bin:/bin
Restart=on-failure

[Install]
WantedBy=default.target
EOF
}

init_slot() {
  local n="$1" s
  mkdir -p "$UNIT_DIR" "$RUN_ROOT/slot$n"
  for s in "${BACKEND_SERVICES[@]}"; do
    write_real_unit "$n" "$s"
    [ "$n" = "$BASELINE" ] || write_forwarder_units "$n" "$s"
  done
  [ "$n" != "$BASELINE" ] || write_azurite_unit
  sctl daemon-reload
  if [ "$n" != "$BASELINE" ]; then
    for s in "${BACKEND_SERVICES[@]}"; do
      sctl is-active --quiet "$(unit_name "$n" "$s").service" || sctl enable --now "$(unit_name "$n" "$s")-fwd.socket" 2>/dev/null
    done
    mkdir -p "$WEB_ROOT/slot$n"
    for s in "${WEB_SERVICES[@]}"; do
      [[ "$(readlink "$WEB_ROOT/slot$n/$s" || true)" == .dist/* ]] || ln -sfn "../slot$BASELINE/$s" "$WEB_ROOT/slot$n/$s"
    done
  fi
}

# ---------------------------------------------------------------------------
# Dependencies and builds
# ---------------------------------------------------------------------------
stamp_run() { # stamp-name hash-file command...
  local stamp="$RUN_ROOT/stamps/$1.$(echo "$PWD" | md5sum | cut -c1-8)" file="$2"; shift 2
  local want; want="$(md5sum "$file" | cut -d' ' -f1)"
  if [ "$(cat "$stamp" 2>/dev/null)" != "$want" ]; then
    "$@"; mkdir -p "$(dirname "$stamp")"; echo "$want" >"$stamp"
  fi
}

with_build_lock() { mkdir -p "$RUN_ROOT"; flock -o "$BUILD_LOCK" "$@"; }

build_web() { # src slot app
  local src="$1" n="$2" app="$3" dist ts
  ts="$(date +%s)"
  (
    cd "$src/clients/web-apps"
    stamp_run "npm-web" package-lock.json npm ci
    NODE_OPTIONS="--max-old-space-size=4096" with_build_lock nice -n 10 \
      npx turbo run build --filter="$app" -- --mode=production
  )
  dist="$src/clients/web-apps/apps/$app/dist"
  [ -f "$dist/index.html" ] || die "build of $app produced no $dist/index.html"
  mkdir -p "$WEB_ROOT/slot$n/.dist"
  cp -r --no-preserve=all "$dist" "$WEB_ROOT/slot$n/.dist/$app.$ts"
  local old; old="$(readlink "$WEB_ROOT/slot$n/$app" || true)"
  ln -sfn ".dist/$app.$ts" "$WEB_ROOT/slot$n/$app.tmp" && mv -T "$WEB_ROOT/slot$n/$app.tmp" "$WEB_ROOT/slot$n/$app"
  case "$old" in .dist/*) rm -rf "$WEB_ROOT/slot$n/$old" ;; esac
  record "$n" "$app" "$src"
}

dotnet_project() { [ "$1" = accounts-api ] && echo AccountsAPIs || echo WorkspaceAPIs; }

require_own_databases() { # slot envfile
  [ "$1" != "$BASELINE" ] && [ "$(db_mode_of "$1")" = own ] || return 0
  grep -q "^POSTGRESQL_.*=WT$1_" "$2" || die "$2 does not point at WT$1_* databases; this API runs migrations on startup and would change a shared database"
}

build_dotnet() { # src slot service
  local src="$1" n="$2" s="$3" proj stage bin envfile
  proj="$(dotnet_project "$s")"
  stage="$RUN_ROOT/slot$n/$s/bin.new"; bin="$RUN_ROOT/slot$n/$s/bin"
  envfile="$src/apis/WorcBackend-legacy/$proj/.env.local"
  [ -f "$envfile" ] || die "missing $envfile (run scripts/initial-setup.sh / create-worktree.sh)"
  require_own_databases "$n" "$envfile"
  [ "$s" != workspace-api ] || build_corsair_configs "$src"
  rm -rf "$stage"
  with_build_lock nice -n 10 dotnet publish "$src/apis/WorcBackend-legacy/$proj/$proj.csproj" -c Release -o "$stage" \
    -p:UseAppHost=false -p:DebugType=None --nologo -v q
  local edits=(-e "s/^APP_BASE_URL=.*/APP_BASE_URL=$(issuer_host)/") k
  if [ "$(db_mode_of "$n")" = baseline ]; then
    for k in "${DB_KEYS[@]}"; do edits+=(-e "s/^$k=.*/$k=$(baseline_db "$k")/"); done
  fi
  sed "${edits[@]}" "$envfile" >"$stage/.env.local"
  sctl stop "$(unit_name "$n" "$s").service" 2>/dev/null || true
  rm -rf "$bin" && mv "$stage" "$bin"
}

venv_works() { # dir
  "$1/venv/bin/python" -m pip --version >/dev/null 2>&1
}

build_llmpipeline() {
  local src="$1"
  venv_works "$src/apis/llmpipeline" || die "no working venv in $src/apis/llmpipeline; delete its venv and run scripts/initial-setup.sh"
  ( cd "$src/apis/llmpipeline" && stamp_run "pip-llm" requirements.txt venv/bin/pip install -q -r requirements.txt )
}

build_sandbox_api() { # src slot
  local src="$1" n="$2" dir image
  dir="$src/apis/sandbox"
  [ -f "$dir/.env.local" ] || die "missing $dir/.env.local (run scripts/initial-setup.sh / create-worktree.sh)"
  [ -S "$DOCKER_SOCK" ] && command -v sg >/dev/null && sandbox_docker info >/dev/null 2>&1 || die "the code sandbox needs Docker running, and $USER in the docker group"
  if ! venv_works "$dir"; then
    command -v python3.12 >/dev/null || die "no working venv in $dir, and no python3.12 to create it"
    say "creating the sandbox's Python 3.12 venv"
    ( cd "$dir" && rm -rf venv && python3.12 -m venv venv && venv/bin/pip install -q -r requirements.txt )
  fi
  ( cd "$dir" && stamp_run "pip-sandbox" requirements.txt venv/bin/pip install -q -r requirements.txt )
  image="$(sandbox_image "$n")"
  say "building the sandbox image $image (cached layers make a repeat quick)"
  ( cd "$src/deploy/docker/sandbox" && sandbox_docker build -q -t "$image" . >/dev/null )
}

write_sandbox_env() { # slot
  local n="$1" dir
  dir="$(src_of "$n")/apis/sandbox"
  [ -f "$dir/.env.local" ] || return 0
  { grep -vE '^SANDBOX_IMAGE=' "$dir/.env.local"; printf 'SANDBOX_IMAGE=%s\n' "$(sandbox_image "$n")"; } \
    | write_if_changed "$RUN_ROOT/slot$n/sandbox-api/.env.local" || true
}

build_corsair() {
  local src="$1"
  ( cd "$src/apis/corsair"
    stamp_run "npm-corsair" package-lock.json npm ci --force
    with_build_lock nice -n 10 npm run build )
}

build_corsair_configs() { # src
  ( cd "$1/apis/corsair"
    local out="../WorcBackend-legacy/WorkspaceAPIs/Features/CloudConnectors/ConfigFiles/Corsair" want
    want="$(find package-lock.json src -type f ! -name '*.test.ts' -exec md5sum {} + | sort -k2 | md5sum | cut -d' ' -f1)"
    [ "$(cat "$out/.generated-from" 2>/dev/null)" != "$want" ] || return 0
    say "generating the Corsair action configs the Workspace API serves"
    stamp_run "npm-corsair" package-lock.json npm ci --force
    with_build_lock nice -n 10 npm run generate:configs >/dev/null
    echo "$want" >"$out/.generated-from" )
}

record() { # slot service src
  mkdir -p "$RUN_ROOT/slot$1/info"
  printf '%s %s %s\n' "$(git -C "$3" rev-parse --short HEAD)" "$(git -C "$3" rev-parse --abbrev-ref HEAD)" "$(date '+%F %T')" >"$RUN_ROOT/slot$1/info/$2"
}

start_backend() { # slot service
  local n="$1" s="$2" name p i
  name="$(unit_name "$n" "$s")"; p="$(port_of "$n" "$s")"
  sctl stop "$name-fwd.socket" "$name-fwd.service" 2>/dev/null || true
  if ! sctl is-active --quiet "$name.service" && (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null; then
    die "port $p is already served by another process (for example a 'dekit start' of $s); stop that one, then deploy again"
  fi
  sctl enable "$name.service" >/dev/null 2>&1 || true
  sctl restart "$name.service"
  for i in $(seq 1 90); do
    (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null && return 0
    sctl is-failed --quiet "$name.service" && break
    sleep 1
  done
  journalctl --user -u "$name.service" -n 30 --no-pager >&2 || true
  die "$s did not start on port $p"
}

backend_env_file() { # src service
  case "$2" in
    accounts-api) echo "$1/apis/WorcBackend-legacy/AccountsAPIs/.env.local" ;;
    workspace-api) echo "$1/apis/WorcBackend-legacy/WorkspaceAPIs/.env.local" ;;
    llmpipeline) echo "$1/apis/llmpipeline/.env.local" ;;
    corsair) echo "$1/apis/corsair/.env.local" ;;
    sandbox-api) echo "$1/apis/sandbox/.env.local" ;;
  esac
}

active_backends() { # slot
  local s
  for s in "${DATABASE_SERVICES[@]}"; do ! sctl is-active --quiet "$(unit_name "$1" "$s").service" || echo "$s"; done
}

choose_database_mode() { # src servicesArrayName; may add services and records the slot's mode
  local src="$1" mode prev="" s wants=0
  local -n list="$2"
  local running; mapfile -t running < <(active_backends "$SLOT")
  for s in "${list[@]}"; do uses_database "$s" && wants=1; done
  [ "$wants" = 1 ] || return 0
  [ ! -f "$(db_mode_file "$SLOT")" ] || prev="$(cat "$(db_mode_file "$SLOT")")"
  [ -n "$prev" ] || [ "${#running[@]}" -eq 0 ] || prev=own
  mode=baseline; ! branch_has_migrations "$src" || mode=own
  if [ "$mode" = own ]; then
    ok "databases: the branch adds migrations, so all backends of slot $SLOT deploy on its own WT${SLOT}_* databases"
    list+=("${DATABASE_SERVICES[@]}")
  else
    ok "databases: no new migrations, so the backends of slot $SLOT use the baseline's databases"
    [ "$prev" != own ] || { say "slot $SLOT's running backends move to the baseline's databases"; list+=("${running[@]}"); }
  fi
  mapfile -t list < <(printf '%s\n' "${list[@]}" | awk '!seen[$0]++')
  mkdir -p "$RUN_ROOT/slot$SLOT"; echo "$mode" >"$(db_mode_file "$SLOT")"
}

cmd_deploy() {
  detect_slot; check_slot "$SLOT"
  [ "$SLOT" != "$BASELINE" ] || die "slot $BASELINE is the baseline every slot shares; update it with '$0 baseline'"
  [ "$#" -gt 0 ] || die "name the services to deploy"
  deploy_services "$@"
}

deploy_services() {
  local services s src webs=() backends=() started=$SECONDS; mapfile -t services < <(expand_services "$@")
  src="$(src_of "$SLOT")"
  section "Deploying to slot $SLOT (https://$(host_of "$SLOT")/)"
  [ "$SLOT" = "$BASELINE" ] || choose_database_mode "$src" services
  [ -d "$WEB_ROOT" ] || die "run '$0 setup' first"
  [ -f "$(vhost_file "$SLOT")" ] || die "no nginx vhost for slot $SLOT; run '$0 setup'"
  init_slot "$SLOT"
  ok "slot $SLOT is set up: web root, nginx vhost, systemd units"
  for s in "${services[@]}"; do if is_web "$s"; then webs+=("$s"); else backends+=("$s"); fi; done
  say "services: ${services[*]}"
  steps_begin $((${#webs[@]} + 2 * ${#backends[@]}))
  for s in "${webs[@]}"; do
    step "Build web app $s (waits for other builds)"
    build_web "$src" "$SLOT" "$s"
    step_done "$s built; the slot serves it at /$s/"
  done
  for s in "${backends[@]}"; do ! uses_database "$s" || require_own_databases "$SLOT" "$(backend_env_file "$src" "$s")"; done
  for s in "${backends[@]}"; do
    case "$s" in
      accounts-api|workspace-api)
        step "Publish $s with dotnet (waits for other builds)"
        build_dotnet "$src" "$SLOT" "$s" ;;
      llmpipeline)
        step "Install llmpipeline's Python packages (skipped when requirements.txt is unchanged)"
        build_llmpipeline "$src" ;;
      corsair)
        step "Build corsair (waits for other builds)"
        build_corsair "$src" ;;
      sandbox-api)
        step "Install the sandbox's Python packages and build its container image"
        build_sandbox_api "$src" "$SLOT" ;;
    esac
    step_done "$s built"
    record "$SLOT" "$s" "$src"
    step "Start $s on port $(port_of "$SLOT" "$s")"
    start_backend "$SLOT" "$s"
    step_done "$s is listening on port $(port_of "$SLOT" "$s")"
  done
  [ "$SLOT" != "$BASELINE" ] || sctl enable --now avintra-azurite.service >/dev/null 2>&1 || true
  note_live "$SLOT"
  printf '\n%s✓ Deployed in %s.%s Open %shttps://%s/%s\n' "$C_TITLE" "$(duration "$started")" "$C_RESET" "$C_BOLD" "$(host_of "$SLOT")" "$C_RESET"
}

cmd_reset() {
  detect_slot; check_slot "$SLOT"
  [ "$SLOT" != "$BASELINE" ] || die "slot $BASELINE is the baseline; nothing to reset"
  local services s name old
  if [ "$#" -eq 0 ]; then set -- all; fi
  mapfile -t services < <(expand_services "$@")
  if [ "$(db_mode_of "$SLOT")" = own ]; then
    for s in "${services[@]}"; do
      ! uses_database "$s" || { services+=("${DATABASE_SERVICES[@]}"); break; }
    done
    mapfile -t services < <(printf '%s\n' "${services[@]}" | awk '!seen[$0]++')
  fi
  section "Resetting slot $SLOT to the baseline"
  init_slot "$SLOT"
  for s in "${services[@]}"; do
    if is_web "$s"; then
      old="$(readlink "$WEB_ROOT/slot$SLOT/$s" || true)"
      ln -sfn "../slot$BASELINE/$s" "$WEB_ROOT/slot$SLOT/$s.tmp" && mv -T "$WEB_ROOT/slot$SLOT/$s.tmp" "$WEB_ROOT/slot$SLOT/$s"
      case "$old" in .dist/*) rm -rf "$WEB_ROOT/slot$SLOT/$old" ;; esac
      ok "$s serves the baseline's build"
    else
      name="$(unit_name "$SLOT" "$s")"
      sctl disable --now "$name.service" 2>/dev/null || true
      sctl start "$name-fwd.socket"
      rm -rf "$RUN_ROOT/slot$SLOT/$s"
      [ "$s" != sandbox-api ] || sandbox_docker rmi "$(sandbox_image "$SLOT")" >/dev/null 2>&1 || true
      ok "$s stopped; port $(port_of "$SLOT" "$s") forwards to the baseline"
    fi
    rm -f "$RUN_ROOT/slot$SLOT/info/$s"
  done
  [ -n "$(active_backends "$SLOT")" ] || rm -f "$(db_mode_file "$SLOT")"
  note_live "$SLOT"
  printf '\n%s✓ Slot %s reset:%s %s\n' "$C_TITLE" "$SLOT" "$C_RESET" "${services[*]}"
}

cmd_status() {
  local slots=("$@") n s state
  [ "$#" -gt 0 ] || mapfile -t slots < <(existing_slots)
  printf '%-5s %-14s %-9s %s\n' SLOT SERVICE STATE SOURCE
  for n in "${slots[@]}"; do
    for s in "${ALL_SERVICES[@]}"; do
      if is_web "$s"; then
        if [[ "$(readlink "$WEB_ROOT/slot$n/$s" 2>/dev/null)" == .dist/* ]]; then state=own
        elif [ "$n" = "$BASELINE" ]; then state=unbuilt
        else state=baseline; fi
      else
        if sctl is-active --quiet "$(unit_name "$n" "$s").service"; then state=own
        elif [ "$n" = "$BASELINE" ]; then state=stopped
        else state=baseline; fi
      fi
      printf '%-5s %-14s %-9s %s\n' "$n" "$s" "$state" "$([ "$state" = own ] && cat "$RUN_ROOT/slot$n/info/$s" 2>/dev/null || true)"
    done
  done
  for n in "${slots[@]}"; do
    [ "$n" = "$BASELINE" ] || [ -z "$(active_backends "$n")" ] || printf 'slot %s backends use the %s databases\n' "$n" "$([ "$(db_mode_of "$n")" = own ] && echo "slot's own WT${n}_*" || echo "baseline's")"
  done
  for n in "${slots[@]}"; do note_live "$n"; done
  printf '\nmemory of running Avintra units:\n'
  sctl list-units 'avintra-*.service' --no-legend --plain 2>/dev/null | awk '{print $1}' | while read -r u; do
    printf '  %-40s %s\n' "$u" "$(sctl show "$u" -p MemoryCurrent --value 2>/dev/null | awk '{ if ($1 ~ /^[0-9]+$/) printf "%d MB", $1/1048576; else print "n/a" }')"
  done
}

cmd_units() {
  local n s
  section "Rewriting the systemd units of every slot"
  for n in $(existing_slots); do init_slot "$n"; ok "slot $n units written"; done
  for n in $(existing_slots); do
    for s in "${BACKEND_SERVICES[@]}"; do
      ! sctl is-active --quiet "$(unit_name "$n" "$s").service" || { sctl restart "$(unit_name "$n" "$s").service"; ok "slot $n $s restarted"; }
    done
  done
  printf '\n%s✓ Units rewritten; running services restarted%s\n' "$C_TITLE" "$C_RESET"
}

cmd_logs() {
  detect_slot
  local s="${1:?service}"; shift
  journalctl --user -u "$(unit_name "$SLOT" "$s").service" --no-pager "${@:--n100}"
}

cmd_baseline() {
  local ref=""
  [ "${1:-}" != "--ref" ] || ref="${2:?ref}"
  section "Updating the baseline (slot $BASELINE, the main checkout)"
  [ -z "$(git -C "$MAIN" status --porcelain)" ] || die "$MAIN has uncommitted or untracked files; the baseline builds only a clean checkout"
  ok "main checkout is clean"
  say "updating the main checkout to ${ref:-origin/main}"
  git -C "$MAIN" fetch --quiet origin
  if [ -n "$ref" ]; then
    git -C "$MAIN" checkout --quiet --detach "$ref"
  else
    git -C "$MAIN" switch --quiet main
    git -C "$MAIN" merge --quiet --ff-only origin/main
    [ "$(git -C "$MAIN" rev-parse HEAD)" = "$(git -C "$MAIN" rev-parse origin/main)" ] || die "local main has commits that are not on origin/main"
  fi
  ok "main checkout is at $(git -C "$MAIN" log -1 --format='%h %s')"
  SLOT="$BASELINE"
  deploy_services all
}

# ---------------------------------------------------------------------------
# nginx
# ---------------------------------------------------------------------------
web_location() { # slot app
  local port; port="$(live_port "$1" "$2")"
  if [ -n "$port" ]; then
    # IMPORTANT NOTE: ^~ keeps the static /assets/ regex location from answering for a live app.
    echo "    location ^~ /$2/ { proxy_pass http://[::1]:$port; proxy_read_timeout 1h; }"
  else
    echo "    location /$2/ { add_header Cache-Control \"no-cache\"; try_files \$uri \$uri.html \$uri/ /$2/index.html; }"
  fi
}

cmd_vhost() {
  local n="${1:?slot}" s accounts workspace llm corsair cookie_domain="" extra=""
  accounts="$(port_of "$n" accounts-api)"; workspace="$(port_of "$n" workspace-api)"
  llm="$(port_of "$n" llmpipeline)"; corsair="$(port_of "$n" corsair)"
  if [ "$n" = "$BASELINE" ]; then extra="
    # Services outside wt-deploy, served when started by hand.
    location /atlas/ { proxy_pass http://localhost:3007; }
    location /crm/api { proxy_pass http://localhost:4101/api/; }
    location /crm/ { proxy_pass http://localhost:3102; }
"; else cookie_domain="
    # IMPORTANT NOTE: every slot's APIs run with the baseline's APP_BASE_URL, which they use as the cookie Domain; without this rewrite the browser rejects the session cookies.
    proxy_cookie_domain $(issuer_host) $(host_of "$n");"; fi
  cat <<EOF
# Generated by scripts/wt-deploy.sh vhost $n; do not edit.
server {
    listen 443 ssl;
    server_name $(host_of "$n");
    http2 on;

    include /etc/nginx/snippets/avplatform-common.conf;
$cookie_domain

    # NOTE: API locations first. Each API port is the slot's own service or an idle forwarder to the baseline.
    location /files/ { proxy_pass http://localhost:$accounts/api/; }

    location ~ ^/accounts/api/(auth|me) {
        gzip off;
        rewrite ^/accounts/api/(.*)\$ /api/\$1 break;
        proxy_pass http://localhost:$accounts;
    }
    location /accounts/api/ { proxy_pass http://localhost:$accounts/api/; }
    location /corsair/api/ { proxy_pass http://localhost:$corsair/api/; }
    location /llmpipeline/api/ { proxy_pass http://localhost:$llm/api/; }
    location ~ ^/workspace/api/(vault-credential) {
        gzip off;
        rewrite ^/workspace/api/(.*)\$ /api/\$1 break;
        proxy_pass http://localhost:$workspace;
    }
    location /workspace/api/ { proxy_pass http://localhost:$workspace/api/; }
$extra
    # Web apps: static builds, each slot directory a symlink to its own build or the baseline's.
    root $WEB_ROOT/slot$n;
    absolute_redirect off;
    location = / { return 301 /accounts/; }
    location ~ ^/(accounts|workspace|studio)/assets/ { try_files \$uri =404; }
    location = /workspace/chat-preview.html {
        include /etc/nginx/snippets/common_chat_preview_headers.conf;
        try_files \$uri =404;
    }
$(for s in "${WEB_SERVICES[@]}"; do web_location "$n" "$s"; done)
}
EOF
}

cmd_setup() {
  local n tmp conf host
  section "Setting up the web root, nginx and hosts entries (asks for your sudo password)"
  steps_begin 3
  step "Create the web root $WEB_ROOT and label it for nginx (SELinux)"
  sudo install -d -o "$USER" -g "$(id -gn)" -m 755 "$WEB_ROOT"
  if command -v semanage >/dev/null; then
    sudo semanage fcontext -a -t httpd_sys_content_t "$WEB_ROOT(/.*)?" 2>/dev/null \
      || sudo semanage fcontext -m -t httpd_sys_content_t "$WEB_ROOT(/.*)?"
    sudo restorecon -R "$WEB_ROOT"
  else
    sudo chcon -R -t httpd_sys_content_t "$WEB_ROOT"
  fi
  step_done "web root ready"
  step "Write nginx vhosts and /etc/hosts entries for slots $(existing_slots | xargs) (old vhosts are kept as .bak.disabled)"
  sudo install -m 644 "$MAIN/deploy/nginx/common_chat_preview_headers.conf" /etc/nginx/snippets/common_chat_preview_headers.conf
  for n in $(existing_slots); do
    conf="$(vhost_file "$n")"; host="$(host_of "$n")"
    tmp="$(mktemp)"; cmd_vhost "$n" >"$tmp"
    [ ! -f "$conf" ] || sudo cp -n "$conf" "$conf.bak.disabled"
    sudo install -m 644 "$tmp" "$conf"; rm -f "$tmp"
    grep -q "$host" /etc/hosts || echo "127.0.0.1 $host" | sudo tee -a /etc/hosts >/dev/null
    ok "https://$host/"
  done
  step_done "vhosts and hosts entries written"
  step "Check the nginx configuration and reload nginx"
  sudo nginx -t
  sudo systemctl reload nginx
  step_done "nginx reloaded"
  printf '\n%s✓ Setup done.%s Next, if the baseline is not built yet: %s baseline\n' "$C_TITLE" "$C_RESET" "$0"
}

# ---------------------------------------------------------------------------
# Menu: run without arguments in a terminal
# ---------------------------------------------------------------------------
has_terminal() { [ -t 0 ] && [ -t 1 ]; }
cancelled() { echo "  Cancelled, nothing changed."; exit 0; }

restore_terminal() {
  [ "$CAN_REDRAW" = 0 ] || printf '\033[?25h'
  stty "$1" 2>/dev/null || true
}

# Sets CHOSEN to the indexes of the chosen items. Each item is "title|summary|details": the summary sits beside the title,
# and the details of the highlighted item show under the list.
CHOSEN=()
menu() { # single|multi heading item...
  local mode="$1" heading="$2"; shift 2
  local items=("$@") count=$# titles=() summaries=() details=() checked=() cursor=0 drawn=0 hint="" frame=()
  local key rest i all cols width=0 room line pointer box color summary tty_state
  cols="$(tput cols 2>/dev/null || echo 80)"
  [[ "$cols" =~ ^[0-9]+$ ]] && [ "$cols" -ge 40 ] || cols=80
  for i in "${!items[@]}"; do
    IFS='|' read -r 'titles[i]' 'summaries[i]' 'details[i]' <<<"${items[i]}"
    checked[i]=0
    [ "${#titles[i]}" -le "$width" ] || width="${#titles[i]}"
  done
  tty_state="$(stty -g)"
  # shellcheck disable=SC2064
  trap "restore_terminal '$tty_state'" EXIT
  trap 'exit 130' INT TERM
  [ "$CAN_REDRAW" = 0 ] || printf '\033[?25l'
  printf '\n%s%s%s\n\n' "$C_TITLE" "$heading" "$C_RESET"
  while :; do
    frame=()
    for i in "${!items[@]}"; do
      pointer=" " box="" color=""
      if [ "$mode" = multi ]; then box="[ ] "; [ "${checked[i]}" = 0 ] || { box="[x] "; color="$C_OK"; }; fi
      [ "$i" != "$cursor" ] || { pointer=">"; color="$C_ACTIVE"; }
      summary="${summaries[i]}"; room=$((cols - 7 - ${#box} - width))
      if [ "${#summary}" -gt "$room" ]; then if [ "$room" -gt 3 ]; then summary="${summary:0:room-3}..."; else summary=""; fi; fi
      frame+=("$(printf '  %s%s %s%-*s%s  %s%s%s' "$color" "$pointer" "$box" "$width" "${titles[i]}" "$C_RESET" "$C_DIM" "$summary" "$C_RESET")")
    done
    frame+=("")
    if [ -n "${details[cursor]}" ]; then
      while IFS= read -r line; do frame+=("    $line"); done < <(fold -s -w $((cols - 5)) <<<"${details[cursor]}")
      frame+=("")
    fi
    if [ -n "$hint" ]; then frame+=("  $hint")
    elif [ "$mode" = multi ]; then frame+=("  ${C_DIM}up/down move, space select, a all, enter confirm, q quit${C_RESET}")
    else frame+=("  ${C_DIM}up/down move, enter select, q quit${C_RESET}"); fi
    [ "$CAN_REDRAW" = 0 ] || [ "$drawn" = 0 ] || printf '\033[%dA\033[J' "$drawn"
    printf '%s\n' "${frame[@]}"
    drawn="${#frame[@]}"; hint=""
    IFS= read -rsn1 key || exit 1
    if [ "$key" = $'\033' ]; then
      rest=""; IFS= read -rsn2 -t 0.1 rest || true
      key="esc$rest"
    fi
    case "$key" in
      'esc[A'|escOA|k) cursor=$(((cursor + count - 1) % count)) ;;
      'esc[B'|escOB|j) cursor=$(((cursor + 1) % count)) ;;
      " ") [ "$mode" = single ] || checked[cursor]=$((1 - checked[cursor])) ;;
      a)
        [ "$mode" = multi ] || continue
        all=1
        for i in "${!items[@]}"; do [ "${checked[i]}" = 1 ] || all=0; done
        for i in "${!items[@]}"; do checked[i]=$((1 - all)); done ;;
      "")
        CHOSEN=()
        if [ "$mode" = single ]; then CHOSEN=("$cursor"); break; fi
        for i in "${!items[@]}"; do [ "${checked[i]}" = 0 ] || CHOSEN+=("$i"); done
        [ "${#CHOSEN[@]}" = 0 ] || break
        hint="Nothing selected: press space to select, then enter." ;;
      q|esc) cancelled ;;
    esac
  done
  restore_terminal "$tty_state"
  trap - EXIT INT TERM
}

SLOT_ARG=""
confirm_run() { # question command args... ; returns only when the user agrees
  local question="$1" answer; shift
  printf '\n  %sSame as:%s %s%s %s\n\n' "$C_DIM" "$C_RESET" "$0" "$SLOT_ARG" "$*"
  printf '%s%s%s [Y/n] ' "$C_BOLD" "$question" "$C_RESET"
  IFS= read -r answer || cancelled
  [[ "$answer" =~ ^([yY]|[yY][eE][sS])?$ ]] || cancelled
}

own_services() { # slot -> the services this slot runs from its own code
  local s
  for s in "${WEB_SERVICES[@]}"; do [[ "$(readlink "$WEB_ROOT/slot$1/$s" 2>/dev/null)" != .dist/* ]] || echo "$s"; done
  active_backends "$1"
}

service_item() { # slot service deploy|reset -> menu item
  local n="$1" s="$2" summary details
  case "$s" in
    accounts) summary="web app: sign-in and account pages, /accounts/"
      details="Pick it when the branch changes clients/web-apps/apps/accounts or a shared package it uses. Builds a production bundle with Vite (a few minutes)." ;;
    workspace) summary="web app: workspace and flow builder, /workspace/"
      details="Pick it when the branch changes clients/web-apps/apps/workspace or a shared package it uses. Builds a production bundle with Vite (a few minutes)." ;;
    studio) summary="web app: Studio, /studio/"
      details="Pick it when the branch changes clients/web-apps/apps/studio or a shared package it uses. Builds a production bundle with Vite (a few minutes)." ;;
    accounts-api) summary=".NET Accounts API, port $(port_of "$n" "$s")"
      details="Pick it when the branch changes apis/WorcBackend-legacy/AccountsAPIs or a shared library it references. Published with dotnet, then started as a systemd user service." ;;
    workspace-api) summary=".NET Workspace API, port $(port_of "$n" "$s")"
      details="Pick it when the branch changes apis/WorcBackend-legacy/WorkspaceAPIs or a shared library it references. Published with dotnet, then started as a systemd user service." ;;
    llmpipeline) summary="Python LLM pipeline API, port $(port_of "$n" "$s")"
      details="Pick it when the branch changes apis/llmpipeline. Installs its Python packages when requirements.txt changed, then starts it as a systemd user service." ;;
    corsair) summary="Node Corsair sidecar, port $(port_of "$n" "$s")"
      details="Pick it when the branch changes apis/corsair. Builds it with npm, then runs its migrations and starts it as a systemd user service." ;;
    sandbox-api) summary="Python code sandbox API, port $(port_of "$n" "$s")"
      details="Pick it when the branch changes apis/sandbox or deploy/docker/sandbox. Builds the slot's own sandbox image (avintra-sandbox:wt$n) with Docker, then starts it as a systemd user service. It removes every sandbox container of the engine when it starts, so running sandboxes of other slots restart their sessions." ;;
  esac
  ! uses_database "$s" || details+=" If the branch adds a database migration, all four APIs deploy together on the slot's own WT${n}_* databases."
  if [ "$3" = reset ]; then
    if is_web "$s"; then details="The slot serves the baseline's build of $s again, and this slot's build is deleted."
    else details="This slot's $s stops, and its port forwards to the baseline's $s again."; fi
  fi
  [[ " $(own_services "$n" | xargs) " != *" $s "* ]] || summary+=" (deployed)"
  echo "$s|$summary|$details"
}

pick_slot() {
  local n items=() slots=() branch
  mapfile -t slots < <(existing_slots)
  for n in "${slots[@]}"; do
    branch="$(git -C "$(src_of "$n")" rev-parse --abbrev-ref HEAD 2>/dev/null || true)"
    [ "$branch" != HEAD ] || branch="detached at $(git -C "$(src_of "$n")" rev-parse --short HEAD)"
    if [ "$n" = "$BASELINE" ]; then items+=("slot $n|baseline, $branch|The main checkout, served at https://$(host_of "$n")/. Every worktree falls back to it.")
    else items+=("slot $n|$branch|The worktree $(src_of "$n"), served at https://$(host_of "$n")/."); fi
  done
  menu single "This folder is not a worktree. Which slot?" "${items[@]}"
  SLOT="${slots[CHOSEN[0]]}"; SLOT_ARG=" --slot $SLOT"
}

interactive_deploy() {
  local s i items=() picked=()
  for s in "${ALL_SERVICES[@]}"; do items+=("$(service_item "$SLOT" "$s" deploy)"); done
  menu multi "Which services did this branch change? Only these are built; the rest keep using the baseline." "${items[@]}"
  for i in "${CHOSEN[@]}"; do picked+=("${ALL_SERVICES[i]}"); done
  confirm_run "Build and deploy ${picked[*]} to slot $SLOT?" deploy "${picked[@]}"
  cmd_deploy "${picked[@]}"
}

interactive_reset() {
  local s i own=() items=() picked=()
  mapfile -t own < <(own_services "$SLOT")
  [ "${#own[@]}" -gt 0 ] || { ok "slot $SLOT runs nothing of its own: every service already comes from the baseline"; exit 0; }
  for s in "${own[@]}"; do items+=("$(service_item "$SLOT" "$s" reset)"); done
  [ "$(db_mode_of "$SLOT")" != own ] || say "slot $SLOT's APIs use its own WT${SLOT}_* databases, so resetting one API resets all four"
  menu multi "Which services should go back to the baseline? Your code and branch are not touched." "${items[@]}"
  for i in "${CHOSEN[@]}"; do picked+=("${own[i]}"); done
  confirm_run "Reset ${picked[*]} on slot $SLOT to the baseline?" reset "${picked[@]}"
  cmd_reset "${picked[@]}"
}

interactive_logs() {
  local s items=() follow=()
  for s in "${BACKEND_SERVICES[@]}"; do
    if sctl is-active --quiet "$(unit_name "$SLOT" "$s").service"; then items+=("$s|running in slot $SLOT|")
    elif [ "$SLOT" = "$BASELINE" ]; then items+=("$s|stopped|")
    else items+=("$s|not deployed: requests go to the baseline, so this log is empty or old|"); fi
  done
  menu single "Which API's log? (web apps are static files and have no log)" "${items[@]}"
  s="${BACKEND_SERVICES[CHOSEN[0]]}"
  menu single "How much of the $s log?" \
    "Last 100 lines|print them and return|" \
    "Follow|print new lines as they come, until Ctrl+C|Use it while you reproduce a problem in the browser."
  [ "${CHOSEN[0]}" = 0 ] || follow=(-f -n 50)
  cmd_logs "$s" "${follow[@]}"
}

interactive_baseline() {
  local ref="" args=()
  menu single "Rebuild the baseline from which code?" \
    "Latest origin/main|the usual choice|Fast-forwards the main checkout's main branch to origin/main." \
    "A branch, tag or commit|you type it|Detaches the main checkout at that ref, for example to check the baseline at an older commit. Run this again with 'Latest origin/main' to go back."
  if [ "${CHOSEN[0]}" = 1 ]; then
    printf '%sRef:%s ' "$C_BOLD" "$C_RESET"; IFS= read -r ref || cancelled
    [ -n "$ref" ] || cancelled
    args=(--ref "$ref")
  fi
  confirm_run "Rebuild and restart every baseline service? It takes several minutes, and worktrees that fall back to it see its services restart." baseline "${args[@]}"
  cmd_baseline "${args[@]}"
}

cmd_interactive() {
  has_terminal || { usage; exit 1; }
  local top branch own keys=() items=()
  if [ -z "$SLOT" ]; then
    top="$(git rev-parse --show-toplevel 2>/dev/null || true)"
    if [ "$top" = "$MAIN" ]; then SLOT="$BASELINE"
    elif [[ "$(basename "$top")" =~ ^wt-([0-9]+)$ ]]; then SLOT="${BASH_REMATCH[1]}"
    else pick_slot; fi
  else SLOT_ARG=" --slot $SLOT"; fi
  check_slot "$SLOT"
  branch="$(git -C "$(src_of "$SLOT")" rev-parse --abbrev-ref HEAD)"
  [ "$branch" != HEAD ] || branch="detached at $(git -C "$(src_of "$SLOT")" rev-parse --short HEAD)"
  own="$(own_services "$SLOT" | xargs)"

  section "wt-deploy: slot $SLOT$([ "$SLOT" != "$BASELINE" ] || echo ' (the baseline)')"
  printf '  %-6s https://%s/\n  %-6s %s (%s)\n' URL "$(host_of "$SLOT")" Code "$(src_of "$SLOT")" "$branch"
  if [ "$SLOT" = "$BASELINE" ]; then printf '  %-6s %s\n' Runs "${own:-nothing yet: run 'Update the baseline'}"
  else printf '  %-6s %s\n' Runs "${own:+$own from this worktree; }everything else from the baseline"; fi

  if [ "$SLOT" = "$BASELINE" ]; then
    keys+=(baseline); items+=("Update the baseline|pull origin/main and rebuild every service|Every worktree falls back to the baseline, so update it after main moves on. Builds and restarts all services at https://$(host_of "$BASELINE")/. Takes several minutes; the main checkout must have no local changes.")
  else
    keys+=(deploy); items+=("Deploy services|build this worktree's code and serve it at its URL|Pick the services your branch changed: web apps are built into static bundles, APIs are built and started as services. Everything you do not pick keeps using the baseline. Run it again after each change you want to see.")
    keys+=(reset); items+=("Reset to the baseline|stop this slot's own services|Picked services go back to the baseline's build or API. Use it when you finish testing, or to free memory. Your code and branch are not touched.")
  fi
  keys+=(status); items+=("Show status|what every slot runs, and memory use|Lists, per slot, which services run their own code (own) and which fall back to the baseline, then the memory of each running service. Changes nothing.")
  keys+=(logs); items+=("Read an API's log|recent output of one service|Shows the systemd journal of an API in this slot. Use it when a deployed API does not start or returns errors.")
  [ "$SLOT" = "$BASELINE" ] || { keys+=(live); items+=("Hot reload a web app|open wt-live.sh|Serves a web app from a Vite dev server at the same URL, so edits show without a rebuild. Opens the wt-live.sh menu."); }
  keys+=(setup); items+=("Machine setup|nginx sites, hosts entries, web root (sudo)|Run it once on a new machine, and again after scripts/create-worktree.sh adds a worktree, so that worktree's https://wt<N>-avintra.aventisia.com address works. Asks for your sudo password.")
  keys+=(units); items+=("Rewrite service units|only after wt-deploy.sh itself changes|Regenerates every slot's systemd unit files and restarts the services that are running. Needed only when this script changes how services start.")
  keys+=(quit); items+=("Quit|leave without changing anything|")

  menu single "What do you want to do?" "${items[@]}"
  case "${keys[CHOSEN[0]]}" in
    deploy) interactive_deploy ;;
    reset) interactive_reset ;;
    status) echo; cmd_status ;;
    logs) interactive_logs ;;
    baseline) interactive_baseline ;;
    live) cd "$(src_of "$SLOT")" && exec "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/wt-live.sh" ;;
    setup) confirm_run "Run machine setup now?" setup; cmd_setup ;;
    units) confirm_run "Rewrite every slot's units and restart the running services?" units; cmd_units ;;
    quit) cancelled ;;
  esac
}

# ---------------------------------------------------------------------------
SLOT=""
args=()
while [ "$#" -gt 0 ]; do
  case "$1" in
    --slot) SLOT="${2:?}"; shift 2 ;;
    *) args+=("$1"); shift ;;
  esac
done
set -- "${args[@]:-}"
cmd="${1:-}"; [ "$#" -eq 0 ] || shift
case "$cmd" in
  setup) cmd_setup ;;
  deploy) cmd_deploy "$@" ;;
  reset) cmd_reset "$@" ;;
  status) cmd_status "$@" ;;
  logs) cmd_logs "$@" ;;
  baseline) cmd_baseline "$@" ;;
  units) cmd_units ;;
  vhost) cmd_vhost "$@" ;;
  "") cmd_interactive ;;
  -h|--help|help) usage ;;
  *) usage; exit 1 ;;
esac
