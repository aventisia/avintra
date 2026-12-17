#!/usr/bin/env bash
# wt-live: serve a worktree slot's web apps from live Vite dev servers (hot reload) instead of the static builds of wt-deploy.sh.
# The URL stays https://wt<N>-avintra.aventisia.com/<app>/.
#
# Usage (run inside a worktree named wt-<N>; calls sudo for nginx, or run it with sudo):
#   wt-live.sh                  menu: choose on or off, then the apps (arrow keys, space, enter)
#   wt-live.sh on [app...]      start `npm run dev` for these apps and point the slot's nginx vhost at them
#   wt-live.sh off [app...]     back to the static build, and stop the dev servers this script started
#   wt-live.sh status           what serves each app
# on and off without an app open the menu; without a terminal (scripts, agents) name the apps.
# Apps: accounts workspace studio, or all. global-admin and desktop-app have no slot URL, so they are not supported.
# PID, port and log files: local-logs/live/ in the worktree.

set -euo pipefail

APPS=(accounts workspace studio)
START_TIMEOUT=90

die() { printf 'wt-live: %s\n' "$*" >&2; exit 1; }
say() { printf '==> %s\n' "$*"; }
usage() { sed -n '2,13p' "$0"; }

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
  [ "$#" -gt 0 ] || { pick_apps on; set -- "${PICKED[@]}"; }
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
  [ "$#" -gt 0 ] || { pick_apps off; set -- "${PICKED[@]}"; }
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

C_TITLE="" C_ACTIVE="" C_CHECKED="" C_DIM="" C_RESET=""
CAN_REDRAW=0
if [ -t 1 ] && [ "${TERM:-dumb}" != dumb ]; then
  CAN_REDRAW=1
  if [ -z "${NO_COLOR:-}" ]; then
    C_TITLE=$'\033[1;32m' C_ACTIVE=$'\033[1;36m' C_CHECKED=$'\033[32m' C_DIM=$'\033[2m' C_RESET=$'\033[0m'
  fi
fi

has_terminal() { [ -t 0 ] && [ -t 1 ]; }

restore_terminal() {
  [ "$CAN_REDRAW" = 0 ] || printf '\033[?25h'
  stty "$1" 2>/dev/null || true
}

# Sets CHOSEN to the indexes of the chosen labels.
CHOSEN=()
menu() { # single|multi title label...
  local mode="$1" title="$2"; shift 2
  local labels=("$@") count=$# checked=() cursor=0 drawn=0 hint="" key rest i pointer box color all tty_state
  for i in "${!labels[@]}"; do checked[i]=0; done
  tty_state="$(stty -g)"
  # shellcheck disable=SC2064
  trap "restore_terminal '$tty_state'" EXIT
  trap 'exit 130' INT TERM
  [ "$CAN_REDRAW" = 0 ] || printf '\033[?25l'
  printf '\n%s%s%s\n\n' "$C_TITLE" "$title" "$C_RESET"
  while :; do
    [ "$CAN_REDRAW" = 0 ] || [ "$drawn" = 0 ] || printf '\033[%dA\033[J' "$((count + 2))"
    for i in "${!labels[@]}"; do
      pointer=" "; box=""; color=""
      if [ "$mode" = multi ]; then box="[ ] "; [ "${checked[i]}" = 0 ] || { box="[x] "; color="$C_CHECKED"; }; fi
      [ "$i" != "$cursor" ] || { pointer=">"; color="$C_ACTIVE"; }
      printf '  %s%s %s%s%s\n' "$color" "$pointer" "$box" "${labels[i]}" "$C_RESET"
    done
    if [ -n "$hint" ]; then printf '\n  %s\n' "$hint"
    elif [ "$mode" = multi ]; then printf '\n  %sup/down move, space select, a all, enter confirm, q quit%s\n' "$C_DIM" "$C_RESET"
    else printf '\n  %sup/down move, enter confirm, q quit%s\n' "$C_DIM" "$C_RESET"; fi
    drawn=1; hint=""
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
        all=1
        for i in "${!labels[@]}"; do [ "${checked[i]}" = 1 ] || all=0; done
        for i in "${!labels[@]}"; do checked[i]=$((1 - all)); done ;;
      "")
        CHOSEN=()
        if [ "$mode" = single ]; then CHOSEN=("$cursor"); break; fi
        for i in "${!labels[@]}"; do [ "${checked[i]}" = 0 ] || CHOSEN+=("$i"); done
        [ "${#CHOSEN[@]}" = 0 ] || break
        hint="Nothing selected: press space to select an app, then enter." ;;
      q|esc) echo "  Cancelled, nothing changed."; exit 0 ;;
    esac
  done
  restore_terminal "$tty_state"
  trap - EXIT INT TERM
  echo
}

PICKED=()
pick_apps() { # on|off
  local app i title options=() labels=()
  has_terminal || die "name the apps to switch $1 (${APPS[*]}, all)"
  for app in "${APPS[@]}"; do
    if is_static "$app"; then [ "$1" = off ] || options+=("$app")
    else [ "$1" = on ] || options+=("$app"); fi
  done
  if [ "${#options[@]}" -eq 0 ]; then
    if [ "$1" = on ]; then echo "Every app is already live."; else echo "No app is live."; fi
    exit 0
  fi
  for app in "${options[@]}"; do labels+=("$(printf '%-10s %s/%s/' "$app" "${URL#https://}" "$app")"); done
  title="Slot $SLOT: which apps should run live with hot reload?"
  [ "$1" = on ] || title="Slot $SLOT: which live apps should go back to the static build?"
  menu multi "$title" "${labels[@]}"
  for i in "${CHOSEN[@]}"; do PICKED+=("${options[i]}"); done
}

cmd_interactive() {
  local app live=()
  has_terminal || { usage >&2; exit 1; }
  for app in "${APPS[@]}"; do is_static "$app" || live+=("$app"); done
  if [ "${#live[@]}" -eq 0 ]; then cmd_on; return; fi
  menu single "Slot $SLOT: live now: ${live[*]}" "Switch apps on" "Switch apps off" "Show status"
  case "${CHOSEN[0]}" in
    0) cmd_on ;;
    1) cmd_off ;;
    2) cmd_status ;;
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
