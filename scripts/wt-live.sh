#!/usr/bin/env bash
# wt-live: serve a worktree slot's web apps from live Vite dev servers (hot reload) instead of the static builds of wt-deploy.sh.
# The URL stays https://wt<N>-avintra.aventisia.com/<app>/.
#
# Usage (run inside a worktree named wt-<N>; calls sudo for nginx, or run it with sudo):
#   wt-live.sh                  pick apps from a checklist (needs a terminal)
#   wt-live.sh on <app...>      start `npm run dev` for these apps and point the slot's nginx vhost at them
#   wt-live.sh off <app...>     back to the static build, and stop the dev servers this script started
#   wt-live.sh status           what serves each app
# Apps: accounts workspace studio, or all. global-admin and desktop-app have no slot URL, so they are not supported.
# PID, port and log files: local-logs/live/ in the worktree.

set -euo pipefail

APPS=(accounts workspace studio)
START_TIMEOUT=90

die() { printf 'wt-live: %s\n' "$*" >&2; exit 1; }
say() { printf '==> %s\n' "$*"; }
usage() { sed -n '2,12p' "$0"; }

USER_ENV=()
if [ "$EUID" -eq 0 ]; then
  [ -n "${SUDO_USER:-}" ] && [ "$SUDO_USER" != root ] || die "run as your own user, or with sudo from your own user"
  IFS=: read -r _ _ _ _ _ user_home user_shell < <(getent passwd "$SUDO_USER")
  # IMPORTANT NOTE: sudo resets PATH, which hides an nvm-installed npm; only the user's interactive shell knows it.
  user_path="$(runuser -u "$SUDO_USER" -- env HOME="$user_home" USER="$SUDO_USER" TERM=dumb "$user_shell" -ic 'printenv PATH' </dev/null 2>/dev/null | tail -1 || true)"
  USER_ENV=(HOME="$user_home" USER="$SUDO_USER" LOGNAME="$SUDO_USER" PATH="${user_path:-$PATH}")
fi
as_user() { if [ "$EUID" -eq 0 ]; then runuser -u "$SUDO_USER" -- env "${USER_ENV[@]}" "$@"; else "$@"; fi; }
as_root() { if [ "$EUID" -eq 0 ]; then "$@"; else sudo "$@"; fi; }

WT_DEPLOY="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)/wt-deploy.sh"
ROOT="$(as_user git rev-parse --show-toplevel 2>/dev/null || true)"
[[ "$(basename "$ROOT")" =~ ^wt-([0-9]+)$ ]] || die "not inside a wt-<N> worktree"
SLOT="${BASH_REMATCH[1]}"
URL="https://wt$SLOT-avintra.aventisia.com"
CONF="/etc/nginx/conf.d/avplatform-wt$SLOT.conf"
STATIC_ROOT="${AVINTRA_WEB:-/srv/avintra-web}/slot$SLOT"
LIVE_DIR="$ROOT/local-logs/live"

app_dir() { echo "$ROOT/clients/web-apps/apps/$1"; }
port_of() {
  local port
  port="$(sed -n 's/^VITE_PORT=//p' "$(app_dir "$1")/.env" 2>/dev/null | tail -1 | tr -d "\"' \r")"
  [[ "$port" =~ ^[0-9]+$ ]] || die "no VITE_PORT in $(app_dir "$1")/.env"
  echo "$port"
}
pid_of() { cat "$LIVE_DIR/$1.pid" 2>/dev/null || true; }

# IMPORTANT NOTE: a PID can be reused after a reboot, so the recorded process group counts as ours only while a member runs in the app's directory.
is_running() {
  local pid member
  pid="$(pid_of "$1")"
  [ -n "$pid" ] || return 1
  for member in $(pgrep -g "$pid" || true); do
    [ "$(readlink "/proc/$member/cwd" 2>/dev/null || true)" != "$(app_dir "$1")" ] || return 0
  done
  return 1
}
is_routed() { grep -qF "proxy_pass http://[::1]:$(port_of "$1");" "$CONF" 2>/dev/null; }
is_static() { ! is_running "$1" && ! is_routed "$1"; }
port_listeners() { ss -Hltnp "sport = :$1"; }
accepts_connections() { (exec 3<>"/dev/tcp/::1/$1") 2>/dev/null; }

expand_apps() {
  local app out=()
  for app in "$@"; do
    if [ "$app" = all ]; then out+=("${APPS[@]}")
    elif [[ " ${APPS[*]} " == *" $app "* ]]; then out+=("$app")
    else die "unknown app '$app' (${APPS[*]}, all)"; fi
  done
  printf '%s\n' "${out[@]}" | awk '!seen[$0]++'
}

start_server() { # app port
  as_user mkdir -p "$LIVE_DIR"
  as_user setsid --fork bash -c 'cd "$1" && echo $$ >"$2.pid" && VITE_PORT="$3" exec npm run dev >"$2.log" 2>&1 </dev/null' \
    _ "$(app_dir "$1")" "$LIVE_DIR/$1" "$2" </dev/null >/dev/null 2>&1
}

wait_for_server() { # app port
  local i
  for ((i = 0; i < START_TIMEOUT; i++)); do
    sleep 1
    is_running "$1" || break
    ! accepts_connections "$2" || return 0
  done
  tail -n 20 "$LIVE_DIR/$1.log" >&2 2>/dev/null || true
  die "$1 did not start on port $2; full log: $LIVE_DIR/$1.log"
}

stop_server() { # app
  local pid i
  if is_running "$1"; then
    pid="$(pid_of "$1")"
    kill -TERM -- "-$pid" 2>/dev/null || true
    for ((i = 0; i < 50; i++)); do pgrep -g "$pid" >/dev/null || break; sleep 0.2; done
    ! pgrep -g "$pid" >/dev/null || kill -KILL -- "-$pid" 2>/dev/null || true
  fi
  rm -f "$LIVE_DIR/$1.pid"
}

apply_vhost() {
  local tmp output
  tmp="$(mktemp -d)"
  as_user "$WT_DEPLOY" vhost "$SLOT" >"$tmp/new" || { rm -rf "$tmp"; return 1; }
  if cmp -s "$tmp/new" "$CONF"; then rm -rf "$tmp"; return 0; fi
  cp "$CONF" "$tmp/old"
  if as_root install -m 644 "$tmp/new" "$CONF" \
    && { output="$(as_root nginx -t 2>&1)" || { printf '%s\n' "$output" >&2; false; }; } \
    && as_root systemctl reload nginx; then
    rm -rf "$tmp"; return 0
  fi
  cmp -s "$tmp/old" "$CONF" || as_root install -m 644 "$tmp/old" "$CONF" || { printf 'wt-live: could not restore %s; its previous content is in %s\n' "$CONF" "$tmp/old" >&2; return 1; }
  rm -rf "$tmp"
  return 1
}

STARTED=()
NEWLY_ROUTED=()
rollback_on() {
  local app
  for app in "${NEWLY_ROUTED[@]}"; do rm -f "$LIVE_DIR/$app.port"; done
  for app in "${STARTED[@]}"; do stop_server "$app"; done
}

cmd_on() {
  local apps app port
  [ "$#" -gt 0 ] || die "name the apps to switch on (${APPS[*]}, all)"
  apps="$(expand_apps "$@")"; mapfile -t apps <<<"$apps"
  [ -f "$CONF" ] || die "no nginx vhost for slot $SLOT; run 'scripts/wt-deploy.sh setup' first"
  [ -x "$ROOT/clients/web-apps/node_modules/.bin/vite" ] || die "dependencies are missing; run 'npm install --force' in clients/web-apps"
  as_user bash -c 'command -v npm' >/dev/null || die "npm is not on PATH; run this script without sudo"
  for app in "${apps[@]}"; do
    port="$(port_of "$app")"
    is_running "$app" || [ -z "$(port_listeners "$port")" ] \
      || die "port $port ($app) is taken by something this script did not start: $(port_listeners "$port")"
  done

  trap rollback_on EXIT
  trap 'exit 130' INT TERM
  for app in "${apps[@]}"; do
    is_running "$app" && continue
    say "starting $app on port $(port_of "$app")"
    STARTED+=("$app")
    start_server "$app" "$(port_of "$app")"
  done
  for app in "${apps[@]}"; do wait_for_server "$app" "$(port_of "$app")"; done
  for app in "${apps[@]}"; do
    [ -f "$LIVE_DIR/$app.port" ] || NEWLY_ROUTED+=("$app")
    port_of "$app" | as_user tee "$LIVE_DIR/$app.port" >/dev/null
  done
  apply_vhost || die "nginx was not switched; the dev servers started by this run are stopped"
  trap - EXIT INT TERM
  for app in "${apps[@]}"; do say "$app is live: $URL/$app/ (log: $LIVE_DIR/$app.log)"; done
}

cmd_off() {
  local apps app removed=()
  [ "$#" -gt 0 ] || die "name the apps to switch off (${APPS[*]}, all)"
  apps="$(expand_apps "$@")"; mapfile -t apps <<<"$apps"
  for app in "${apps[@]}"; do
    [ -f "$LIVE_DIR/$app.port" ] || continue
    rm -f "$LIVE_DIR/$app.port"; removed+=("$app")
  done
  if ! apply_vhost; then
    for app in "${removed[@]}"; do port_of "$app" | as_user tee "$LIVE_DIR/$app.port" >/dev/null; done
    die "nginx was not switched; the dev servers keep running"
  fi
  for app in "${apps[@]}"; do
    stop_server "$app"
    if [ -f "$STATIC_ROOT/$app/index.html" ]; then say "$app serves the static build: $URL/$app/"
    else say "$app has no static build; run 'scripts/wt-deploy.sh deploy $app'"; fi
    [ -z "$(port_listeners "$(port_of "$app")")" ] || say "port $(port_of "$app") is still held by something this script did not start, left running: $(port_listeners "$(port_of "$app")")"
  done
}

cmd_status() {
  local app state pid
  printf '%-10s %-9s %-6s %-8s %s\n' APP STATE PORT PID URL
  for app in "${APPS[@]}"; do
    pid=-
    if is_running "$app"; then pid="$(pid_of "$app")"; if is_routed "$app"; then state=live; else state=unrouted; fi
    elif is_routed "$app"; then state=stale
    else state=static; fi
    printf '%-10s %-9s %-6s %-8s %s\n' "$app" "$state" "$(port_of "$app")" "$pid" "$URL/$app/"
    case "$state" in
      unrouted) echo "           dev server runs but nginx serves the static build; run 'wt-live.sh on $app' or 'off $app'" ;;
      stale) echo "           nginx points at the port but this script has no dev server there; run 'wt-live.sh on $app' or 'off $app'" ;;
    esac
  done
}

PICKED=()
pick_apps() { # verb app...
  local verb="$1" reply i token; shift
  local options=("$@") checked=()
  for i in "${!options[@]}"; do checked[i]=" "; done
  while :; do
    printf '\nApps to switch %s:\n' "$verb"
    for i in "${!options[@]}"; do printf '  %d) [%s] %s\n' "$((i + 1))" "${checked[i]}" "${options[i]}"; done
    read -rp "Numbers to toggle, a = select all, Enter = confirm, q = quit: " reply || exit 1
    case "$reply" in
      "") break ;;
      q) exit 0 ;;
      a) for i in "${!options[@]}"; do checked[i]=x; done; continue ;;
    esac
    for token in ${reply//,/ }; do
      if [[ "$token" =~ ^[1-9]$ ]] && [ "$token" -le "${#options[@]}" ]; then
        i=$((token - 1))
        if [ "${checked[i]}" = x ]; then checked[i]=" "; else checked[i]=x; fi
      else
        echo "'$token' is not in the list"
      fi
    done
  done
  for i in "${!options[@]}"; do [ "${checked[i]}" != x ] || PICKED+=("${options[i]}"); done
  [ "${#PICKED[@]}" -gt 0 ] || { echo "nothing selected"; exit 0; }
}

cmd_interactive() {
  local app reply static=() live=()
  [ -t 0 ] && [ -t 1 ] || { usage >&2; exit 1; }
  for app in "${APPS[@]}"; do if is_static "$app"; then static+=("$app"); else live+=("$app"); fi; done
  reply=on
  if [ "${#live[@]}" -gt 0 ]; then
    echo "Live now: ${live[*]}"
    read -rp "Switch apps on or off? [on/off]: " reply || exit 1
  fi
  case "$reply" in
    on) [ "${#static[@]}" -gt 0 ] || { echo "every app is already live"; exit 0; }
        pick_apps on "${static[@]}"; cmd_on "${PICKED[@]}" ;;
    off) pick_apps off "${live[@]}"; cmd_off "${PICKED[@]}" ;;
    *) die "answer on or off" ;;
  esac
}

cmd="${1:-}"; [ "$#" -eq 0 ] || shift
case "$cmd" in
  "") cmd_interactive ;;
  on) cmd_on "$@" ;;
  off) cmd_off "$@" ;;
  status) cmd_status ;;
  -h|--help|help) usage ;;
  *) usage >&2; exit 1 ;;
esac
