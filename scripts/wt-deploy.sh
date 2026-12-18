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
#   wt-deploy.sh setup                          web root, SELinux label, nginx vhosts and hosts entries for the baseline and every existing worktree (uses sudo; rerun after create-worktree.sh)
#   wt-deploy.sh deploy <service...>            build and run these services for this slot
#   wt-deploy.sh reset [service...]             back to the baseline for these services (default: all)
#   wt-deploy.sh status [slot]                  what each slot overrides
#   wt-deploy.sh logs <service> [journalctl args]
#   wt-deploy.sh baseline [--ref <ref>]         fast-forward the main checkout to origin/main (or detach it at a ref) and rebuild everything
#   wt-deploy.sh units                          rewrite every slot's systemd units and restart the running ones
#   wt-deploy.sh vhost <slot>                   print the nginx server block for a slot
# Services: accounts workspace studio (web apps), accounts-api workspace-api llmpipeline corsair.
# Groups: web (the three web apps), dotnet (both .NET APIs), all.
# scripts/wt-live.sh serves a slot's web app from its Vite dev server instead of the build; the vhost printed here follows its port files.
#
# Databases: the four backends share data (sessions, tenants, vault credentials), so a slot's backends all use one set of databases.
#   Branch adds no migration: the backends you deploy run against the baseline's databases, and the rest keep forwarding to the baseline.
#   Branch adds a migration (a new file under a Migrations/ folder, or a change to corsair's migration.sql / migrate.ts): all four backends are
#   deployed together on the slot's own WT<N>_* databases, so the migration never touches the baseline's data.

set -euo pipefail

BASELINE=0
MAX_SLOT=50
WEB_SERVICES=(accounts workspace studio)
BACKEND_SERVICES=(accounts-api workspace-api llmpipeline corsair)
ALL_SERVICES=("${WEB_SERVICES[@]}" "${BACKEND_SERVICES[@]}")

WEB_ROOT="${AVINTRA_WEB:-/srv/avintra-web}"
UNIT_DIR="$HOME/.config/systemd/user"

[ "$(id -u)" -ne 0 ] || { printf 'wt-deploy: run as your own user, not with sudo; the script calls sudo where it needs it\n' >&2; exit 1; }

die() { printf 'wt-deploy: %s\n' "$*" >&2; exit 1; }
say() { printf '==> %s\n' "$*"; }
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
  [ -n "$(grep -E '^apis/WorcBackend-legacy/[^/]+/Migrations/|^apis/corsair/(migration\.sql|src/migrate\.ts)$' <<<"$files" || true)" ]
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
is_backend() { [[ " ${BACKEND_SERVICES[*]} " == *" $1 "* ]]; }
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
      exec="$wd/venv/bin/python -c \"import os, dotenv, uvicorn; K=('APP_BASE_URL','ACCOUNTS_API_URL','WORKSPACE_API_URL','UVICORN_PORT','POSTGRESQL_ACCOUNTS_DB_NAME','POSTGRESQL_WORKSPACE_DB_NAME','POSTGRESQL_DATABASE'); P={k: os.environ[k] for k in K if k in os.environ}; L=dotenv.load_dotenv; dotenv.load_dotenv=lambda *a, **k: (L(*a, **k), os.environ.update(P))[0]; uvicorn.run('app.main:app', port=int(os.environ['UVICORN_PORT']))\""
      extra="Environment=ENV=local"$'\n'"Environment=UVICORN_PORT=$(port_of "$n" llmpipeline)"$'\n'"Environment=APP_BASE_URL=$issuer"$'\n'"Environment=ACCOUNTS_API_URL=http://localhost:$(port_of "$n" accounts-api)/api"$'\n'"Environment=WORKSPACE_API_URL=http://localhost:$(port_of "$n" workspace-api)/api"
      pins="$(db_pin_lines "$n")"; [ -z "$pins" ] || extra+=$'\n'"$pins" ;;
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
  say "building web app $app (waits for other builds)"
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
  say "publishing $s (waits for other builds)"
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

build_llmpipeline() {
  local src="$1"
  [ -x "$src/apis/llmpipeline/venv/bin/python" ] || die "no venv in $src/apis/llmpipeline; run scripts/initial-setup.sh"
  ( cd "$src/apis/llmpipeline" && stamp_run "pip-llm" requirements.txt venv/bin/pip install -q -r requirements.txt )
}

build_corsair() {
  local src="$1"
  ( cd "$src/apis/corsair"
    stamp_run "npm-corsair" package-lock.json npm ci --force
    with_build_lock nice -n 10 npm run build )
}

record() { # slot service src
  mkdir -p "$RUN_ROOT/slot$1/info"
  printf '%s %s %s\n' "$(git -C "$3" rev-parse --short HEAD)" "$(git -C "$3" rev-parse --abbrev-ref HEAD)" "$(date '+%F %T')" >"$RUN_ROOT/slot$1/info/$2"
}

start_backend() { # slot service
  local n="$1" s="$2" name p i
  name="$(unit_name "$n" "$s")"; p="$(port_of "$n" "$s")"
  sctl stop "$name-fwd.socket" "$name-fwd.service" 2>/dev/null || true
  sctl enable "$name.service" >/dev/null 2>&1 || true
  sctl restart "$name.service"
  for i in $(seq 1 90); do
    (exec 3<>"/dev/tcp/127.0.0.1/$p") 2>/dev/null && { say "$s listening on $p"; return 0; }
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
  esac
}

active_backends() { # slot
  local s
  for s in "${BACKEND_SERVICES[@]}"; do ! sctl is-active --quiet "$(unit_name "$1" "$s").service" || echo "$s"; done
}

choose_database_mode() { # src servicesArrayName; may add services and records the slot's mode
  local src="$1" mode prev="" s wants=0
  local -n list="$2"
  local running; mapfile -t running < <(active_backends "$SLOT")
  for s in "${list[@]}"; do is_backend "$s" && wants=1; done
  [ "$wants" = 1 ] || return 0
  [ ! -f "$(db_mode_file "$SLOT")" ] || prev="$(cat "$(db_mode_file "$SLOT")")"
  [ -n "$prev" ] || [ "${#running[@]}" -eq 0 ] || prev=own
  mode=baseline; ! branch_has_migrations "$src" || mode=own
  if [ "$mode" = own ]; then
    say "branch adds migrations: deploying all backends of slot $SLOT on its own WT${SLOT}_* databases"
    list+=("${BACKEND_SERVICES[@]}")
  else
    say "no new migrations: backends of slot $SLOT use the baseline's databases"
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
  local services s src; mapfile -t services < <(expand_services "$@")
  src="$(src_of "$SLOT")"
  [ "$SLOT" = "$BASELINE" ] || choose_database_mode "$src" services
  [ -d "$WEB_ROOT" ] || die "run '$0 setup' first"
  [ -f "$(vhost_file "$SLOT")" ] || die "no nginx vhost for slot $SLOT; run '$0 setup'"
  init_slot "$SLOT"
  for s in "${services[@]}"; do
    if is_web "$s"; then build_web "$src" "$SLOT" "$s"; fi
  done
  for s in "${services[@]}"; do
    is_web "$s" || require_own_databases "$SLOT" "$(backend_env_file "$src" "$s")"
  done
  for s in "${services[@]}"; do
    case "$s" in
      accounts-api|workspace-api) build_dotnet "$src" "$SLOT" "$s" ;;
      llmpipeline) build_llmpipeline "$src" ;;
      corsair) build_corsair "$src" ;;
      *) continue ;;
    esac
    record "$SLOT" "$s" "$src"
    start_backend "$SLOT" "$s"
  done
  [ "$SLOT" != "$BASELINE" ] || sctl enable --now avintra-azurite.service >/dev/null 2>&1 || true
  note_live "$SLOT"
  say "slot $SLOT: https://$(host_of "$SLOT")/"
}

cmd_reset() {
  detect_slot; check_slot "$SLOT"
  [ "$SLOT" != "$BASELINE" ] || die "slot $BASELINE is the baseline; nothing to reset"
  local services s name old
  if [ "$#" -eq 0 ]; then set -- all; fi
  mapfile -t services < <(expand_services "$@")
  if [ "$(db_mode_of "$SLOT")" = own ]; then
    for s in "${services[@]}"; do
      ! is_backend "$s" || { services+=("${BACKEND_SERVICES[@]}"); break; }
    done
    mapfile -t services < <(printf '%s\n' "${services[@]}" | awk '!seen[$0]++')
  fi
  init_slot "$SLOT"
  for s in "${services[@]}"; do
    if is_web "$s"; then
      old="$(readlink "$WEB_ROOT/slot$SLOT/$s" || true)"
      ln -sfn "../slot$BASELINE/$s" "$WEB_ROOT/slot$SLOT/$s.tmp" && mv -T "$WEB_ROOT/slot$SLOT/$s.tmp" "$WEB_ROOT/slot$SLOT/$s"
      case "$old" in .dist/*) rm -rf "$WEB_ROOT/slot$SLOT/$old" ;; esac
    else
      name="$(unit_name "$SLOT" "$s")"
      sctl disable --now "$name.service" 2>/dev/null || true
      sctl start "$name-fwd.socket"
      rm -rf "$RUN_ROOT/slot$SLOT/$s"
    fi
    rm -f "$RUN_ROOT/slot$SLOT/info/$s"
  done
  [ -n "$(active_backends "$SLOT")" ] || rm -f "$(db_mode_file "$SLOT")"
  note_live "$SLOT"
  say "slot $SLOT: reset ${services[*]}"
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
  for n in $(existing_slots); do init_slot "$n"; done
  for n in $(existing_slots); do
    for s in "${BACKEND_SERVICES[@]}"; do
      ! sctl is-active --quiet "$(unit_name "$n" "$s").service" || sctl restart "$(unit_name "$n" "$s").service"
    done
  done
  say "units rewritten; running services restarted"
}

cmd_logs() {
  detect_slot
  local s="${1:?service}"; shift
  journalctl --user -u "$(unit_name "$SLOT" "$s").service" --no-pager "${@:--n100}"
}

cmd_baseline() {
  local ref=""
  [ "${1:-}" != "--ref" ] || ref="${2:?ref}"
  [ -z "$(git -C "$MAIN" status --porcelain)" ] || die "$MAIN has uncommitted or untracked files; the baseline builds only a clean checkout"
  say "updating the main checkout to ${ref:-origin/main}"
  git -C "$MAIN" fetch --quiet origin
  if [ -n "$ref" ]; then
    git -C "$MAIN" checkout --quiet --detach "$ref"
  else
    git -C "$MAIN" switch --quiet main
    git -C "$MAIN" merge --quiet --ff-only origin/main
    [ "$(git -C "$MAIN" rev-parse HEAD)" = "$(git -C "$MAIN" rev-parse origin/main)" ] || die "local main has commits that are not on origin/main"
  fi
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
    location /apachecamel/api/ { proxy_pass http://localhost:4005/api/; }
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
  say "web root $WEB_ROOT"
  sudo install -d -o "$USER" -g "$(id -gn)" -m 755 "$WEB_ROOT"
  if command -v semanage >/dev/null; then
    sudo semanage fcontext -a -t httpd_sys_content_t "$WEB_ROOT(/.*)?" 2>/dev/null \
      || sudo semanage fcontext -m -t httpd_sys_content_t "$WEB_ROOT(/.*)?"
    sudo restorecon -R "$WEB_ROOT"
  else
    sudo chcon -R -t httpd_sys_content_t "$WEB_ROOT"
  fi
  say "nginx snippets and vhosts (old vhosts are kept as .bak)"
  sudo install -m 644 "$MAIN/deploy/nginx/common_chat_preview_headers.conf" /etc/nginx/snippets/common_chat_preview_headers.conf
  for n in $(existing_slots); do
    conf="$(vhost_file "$n")"; host="$(host_of "$n")"
    tmp="$(mktemp)"; cmd_vhost "$n" >"$tmp"
    [ ! -f "$conf" ] || sudo cp -n "$conf" "$conf.bak.disabled"
    sudo install -m 644 "$tmp" "$conf"; rm -f "$tmp"
    grep -q "$host" /etc/hosts || echo "127.0.0.1 $host" | sudo tee -a /etc/hosts >/dev/null
  done
  sudo nginx -t
  sudo systemctl reload nginx
  say "setup done; next: $0 baseline"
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
  *) sed -n '2,28p' "$0"; exit 1 ;;
esac
