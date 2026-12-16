#!/usr/bin/env bash
# wt-deploy: look at a worktree's change in the browser without running its full dev stack.
#
# Slot 1 is the baseline: a worktree of origin/main built in release mode and always running.
# Slots 2-50 (the worktrees that exist) are overlays: a worktree runs only the services it changed; every other service port of the
# slot is an idle systemd socket that forwards to slot 1, and every web app is a symlink to slot 1's build.
# Open https://wt<N>-avintra.aventisia.com after `deploy`.
#
# Usage (run inside a worktree named wt-<N>, or pass --slot N):
#   wt-deploy.sh setup                          web root, SELinux label, nginx vhosts and hosts entries for every existing worktree (uses sudo; rerun after create-worktree.sh)
#   wt-deploy.sh deploy <service...>            build and run these services for this slot
#   wt-deploy.sh reset [service...]             back to the baseline for these services (default: all)
#   wt-deploy.sh status [slot]                  what each slot overrides
#   wt-deploy.sh logs <service> [journalctl args]
#   wt-deploy.sh baseline [--ref origin/main]   update slot 1 to a ref and rebuild everything
#   wt-deploy.sh units                          rewrite every slot's systemd units and restart the running ones
#   wt-deploy.sh vhost <slot>                   print the nginx server block for a slot
# Services: accounts workspace studio (web apps), accounts-api workspace-api llmpipeline corsair.
# Groups: web (the three web apps), dotnet (both .NET APIs), all.

set -euo pipefail

BASELINE=1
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
  local n="$1"
  case "$2" in
    accounts-api) echo $((n * 1000 + 400)) ;;
    workspace-api) echo $((n * 1000 + 401)) ;;
    llmpipeline) echo $((n * 1000 + 403)) ;;
    corsair) echo $((n * 1000 + 406)) ;;
    *) die "no port for $2" ;;
  esac
}

src_of() { echo "$WT_BASE/wt-$1"; }
existing_slots() { local n; for n in $(seq 1 "$MAX_SLOT"); do [ ! -d "$(src_of "$n")" ] || echo "$n"; done; }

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
  [[ "$(basename "$top")" =~ ^wt-([0-9]+)$ ]] || die "not inside a wt-<N> worktree; pass --slot N"
  SLOT="${BASH_REMATCH[1]}"
}

check_slot() {
  [[ "$1" =~ ^[0-9]+$ ]] && [ "$1" -ge 1 ] && [ "$1" -le "$MAX_SLOT" ] || die "slot '$1' is not a number from 1 to $MAX_SLOT"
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
  local n="$1" s="$2" src name exec wd extra="" issuer
  src="$(src_of "$n")"; name="$(unit_name "$n" "$s")"; issuer="$(issuer_host)"
  [ -n "$issuer" ] || die "no APP_BASE_URL in slot $BASELINE's AccountsAPIs/.env.local"
  case "$s" in
    accounts-api|workspace-api)
      wd="$RUN_ROOT/slot$n/$s/bin"
      exec="$(command -v dotnet) $( [ "$s" = accounts-api ] && echo AccountsAPIs.dll || echo WorkspaceAPIs.dll )"
      extra="Environment=\"EXTRA_ALLOWED_HOSTS=$(slot_hosts ';')\""$'\n'"Environment=\"EXTRA_CORS_ORIGINS=$(slot_hosts ';' https://)\""$'\n'"Environment=ASPNETCORE_ENVIRONMENT=Localhost"$'\n'"Environment=DOTNET_gcServer=0"$'\n'"Environment=DOTNET_GCHeapHardLimitPercent=25" ;;
    llmpipeline)
      wd="$src/apis/llmpipeline"
      exec="$wd/venv/bin/python -c \"import os, uvicorn; from dotenv import load_dotenv; load_dotenv('.env'); load_dotenv('.env.local', override=True); os.environ['APP_BASE_URL']='$issuer'; uvicorn.run('app.main:app', port=int(os.getenv('UVICORN_PORT') or '$(port_of "$n" llmpipeline)'))\""
      extra="Environment=ENV=local" ;;
    corsair)
      wd="$src/apis/corsair"
      extra="Environment=APP_BASE_URL=$issuer"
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
      [ -e "$WEB_ROOT/slot$n/$s" ] || ln -sfn "../slot$BASELINE/$s" "$WEB_ROOT/slot$n/$s"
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
  [ "$1" = "$BASELINE" ] && return 0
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
  sed "s/^APP_BASE_URL=.*/APP_BASE_URL=$(issuer_host)/" "$envfile" >"$stage/.env.local"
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

cmd_deploy() {
  detect_slot; check_slot "$SLOT"
  [ "$#" -gt 0 ] || die "name the services to deploy"
  local services s src; mapfile -t services < <(expand_services "$@")
  src="$(src_of "$SLOT")"
  [ -d "$WEB_ROOT" ] || die "run '$0 setup' first"
  [ -f "/etc/nginx/conf.d/avplatform-wt$SLOT.conf" ] || die "no nginx vhost for slot $SLOT; run '$0 setup'"
  init_slot "$SLOT"
  for s in "${services[@]}"; do
    if is_web "$s"; then build_web "$src" "$SLOT" "$s"; fi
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
  say "slot $SLOT: https://wt$SLOT-avintra.aventisia.com/"
}

cmd_reset() {
  detect_slot; check_slot "$SLOT"
  [ "$SLOT" != "$BASELINE" ] || die "slot $BASELINE is the baseline; nothing to reset"
  local services s name old
  if [ "$#" -eq 0 ]; then set -- all; fi
  mapfile -t services < <(expand_services "$@")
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
  local ref="origin/main"
  [ "${1:-}" != "--ref" ] || ref="${2:?ref}"
  check_slot "$BASELINE"
  local src; src="$(src_of "$BASELINE")"
  say "updating slot $BASELINE to $ref"
  git -C "$src" fetch --quiet origin
  git -C "$src" checkout --quiet --detach "$ref"
  SLOT="$BASELINE"
  cmd_deploy all
}

# ---------------------------------------------------------------------------
# nginx
# ---------------------------------------------------------------------------
cmd_vhost() {
  local n="${1:?slot}" p=$(( ${1} * 1000 )) cookie_domain=""
  [ "$n" = "$BASELINE" ] || cookie_domain="
    # IMPORTANT NOTE: every slot's APIs run with the baseline's APP_BASE_URL, which they use as the cookie Domain; without this rewrite the browser rejects the session cookies.
    proxy_cookie_domain $(issuer_host) wt$n-avintra.aventisia.com;"
  cat <<EOF
# Generated by scripts/wt-deploy.sh vhost $n; do not edit.
server {
    listen 443 ssl;
    server_name wt$n-avintra.aventisia.com;
    http2 on;

    include /etc/nginx/snippets/avplatform-common.conf;
$cookie_domain

    # NOTE: API locations first. Each API port is the slot's own service or an idle forwarder to the baseline.
    location /files/ { proxy_pass http://localhost:$((p + 400))/api/; }

    location ~ ^/accounts/api/(auth|me) {
        gzip off;
        rewrite ^/accounts/api/(.*)\$ /api/\$1 break;
        proxy_pass http://localhost:$((p + 400));
    }
    location /accounts/api/ { proxy_pass http://localhost:$((p + 400))/api/; }
    location /corsair/api/ { proxy_pass http://localhost:$((p + 406))/api/; }
    location /llmpipeline/api/ { proxy_pass http://localhost:$((p + 403))/api/; }
    location ~ ^/workspace/api/(vault-credential) {
        gzip off;
        rewrite ^/workspace/api/(.*)\$ /api/\$1 break;
        proxy_pass http://localhost:$((p + 401));
    }
    location /workspace/api/ { proxy_pass http://localhost:$((p + 401))/api/; }

    # Web apps: static builds, each slot directory a symlink to its own build or the baseline's.
    root $WEB_ROOT/slot$n;
    absolute_redirect off;
    location = / { return 301 /accounts/; }
    location ~ ^/(accounts|workspace|studio)/assets/ { try_files \$uri =404; }
    location = /workspace/chat-preview.html {
        include /etc/nginx/snippets/common_chat_preview_headers.conf;
        try_files \$uri =404;
    }
    location /accounts/ { add_header Cache-Control "no-cache"; try_files \$uri \$uri.html \$uri/ /accounts/index.html; }
    location /workspace/ { add_header Cache-Control "no-cache"; try_files \$uri \$uri.html \$uri/ /workspace/index.html; }
    location /studio/ { add_header Cache-Control "no-cache"; try_files \$uri \$uri.html \$uri/ /studio/index.html; }
}
EOF
}

cmd_setup() {
  local n tmp ctx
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
    tmp="$(mktemp)"; cmd_vhost "$n" >"$tmp"
    [ ! -f "/etc/nginx/conf.d/avplatform-wt$n.conf" ] || sudo cp -n "/etc/nginx/conf.d/avplatform-wt$n.conf" "/etc/nginx/conf.d/avplatform-wt$n.conf.bak.disabled"
    sudo install -m 644 "$tmp" "/etc/nginx/conf.d/avplatform-wt$n.conf"; rm -f "$tmp"
    grep -q "wt$n-avintra.aventisia.com" /etc/hosts || echo "127.0.0.1 wt$n-avintra.aventisia.com" | sudo tee -a /etc/hosts >/dev/null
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
  *) sed -n '2,21p' "$0"; exit 1 ;;
esac
