#!/usr/bin/env bash
# Expose the depot daemon to the PHONE over the TAILNET only, via `tailscale serve`.
#
# tailscale FUNNEL (public-internet exposure) is FORBIDDEN by epic decision: our WebSocket types
# into bypass-permissions agents, so this script asserts funnel is off and never enables it. It
# binds nothing new — the daemon already listens on 127.0.0.1:<port>; serve reverse-proxies the
# tailnet HTTPS host to it, and env.py adds that host to the Origin/Host allowlist via DEPOT_TS_HOST.
#
# `--check` runs every preflight read (host, funnel state) but exposes NOTHING and mutates nothing.
set -euo pipefail

CHECK=0
case "${1:-}" in
  "") ;;
  --check) CHECK=1 ;;
  # A typo must NOT silently fall through to the real, exposing path.
  *) echo "usage: serve-setup.sh [--check]" >&2; exit 2 ;;
esac

# Port mirrors env.py: prod 33768, dev 33769.
DEPOT_ENV="${DEPOT_ENV:-prod}"
case "$DEPOT_ENV" in
  prod) PORT=33768 ;;
  dev) PORT=33769 ;;
  *) echo "DEPOT_ENV must be prod or dev (got '$DEPOT_ENV')" >&2; exit 2 ;;
esac

command -v python3 >/dev/null 2>&1 || { echo "python3 not found on PATH" >&2; exit 2; }

if command -v tailscale >/dev/null 2>&1; then
  TAILSCALE_BIN="$(command -v tailscale)"
else
  TAILSCALE_BIN="${DEPOT_TAILSCALE_APP:-/Applications/Tailscale.app/Contents/MacOS/Tailscale}"
  [ -x "$TAILSCALE_BIN" ] || {
    echo "tailscale CLI not found on PATH or in the standalone macOS app" >&2
    exit 2
  }
  export TAILSCALE_BE_CLI=1
fi

tailscale() {
  "$TAILSCALE_BIN" "$@"
}

bootstrap_launch_agent() {
  local domain="$1" plist="$2" attempt=1 output status
  while [ "$attempt" -le 5 ]; do
    if output="$(launchctl bootstrap "$domain" "$plist" 2>&1)"; then
      return 0
    else
      status=$?
    fi
    if [ "$attempt" -eq 5 ]; then
      [ -n "$output" ] && echo "$output" >&2
      return "$status"
    fi
    sleep 0.1
    attempt=$((attempt + 1))
  done
}

wait_for_daemon() {
  local health_url="$1" attempt=1
  while [ "$attempt" -le 40 ]; do
    if curl -fsS --max-time 1 "$health_url" >/dev/null 2>&1; then
      return 0
    fi
    sleep 0.25
    attempt=$((attempt + 1))
  done
  echo "daemon did not become healthy at ${health_url} within 10 seconds" >&2
  return 1
}

# Emit the funnel state as a word: "off", "on", or "unknown" (empty / unparseable / unexpected
# output). Uses stdout — NOT the exit code — so a parse failure can't be mistaken for "off".
funnel_state() {
  local json
  json="$(tailscale serve status --json 2>/dev/null || true)"
  printf '%s' "$json" | python3 -c '
import json, sys

try:
    data = json.load(sys.stdin)
except Exception:
    print("unknown"); sys.exit(0)
allow = (data or {}).get("AllowFunnel") or {}
print("on" if any(allow.values()) else "off")
' 2>/dev/null || echo "unknown"
}

# Abort unless funnel is DEFINITIVELY off. Fail CLOSED: "on" and any unparseable/unexpected output
# (a CLI update banner, a transient tailscaled restart) both abort, so we never expose on a false
# "off". Only a clean "off" proceeds. $1 labels which check (preflight / post-serve) is failing.
require_funnel_off() {
  local state
  state="$(funnel_state)"
  case "$state" in
    off) return 0 ;;
    on)
      echo "REFUSING ($1): tailscale funnel is enabled — public exposure is forbidden." >&2
      echo "Disable it with 'tailscale funnel off' and re-run." >&2
      exit 1 ;;
    *)
      echo "REFUSING ($1): could not confirm funnel is OFF from 'tailscale serve status'." >&2
      echo "Aborting to stay safe — re-run once tailscale reports cleanly." >&2
      exit 1 ;;
  esac
}

# Derive the tailnet HTTPS hostname (MagicDNS name), trailing dot stripped.
status_json="$(tailscale status --json 2>/dev/null || echo '{}')"
TS_HOST="$(printf '%s' "$status_json" | python3 -c \
  'import json,sys; print(((json.load(sys.stdin) or {}).get("Self") or {}).get("DNSName","").rstrip("."))')"
[ -n "$TS_HOST" ] || { echo "could not determine tailnet host — is tailscale up and logged in?" >&2; exit 2; }

# FUNNEL-OFF ASSERTION — refuse to touch anything if the public internet can already reach us.
require_funnel_off preflight

TARGET="http://127.0.0.1:${PORT}"

if [ "$CHECK" = 1 ]; then
  echo "preflight OK — nothing exposed, nothing changed:"
  echo "  tailnet host : ${TS_HOST}"
  echo "  daemon port  : ${PORT} (DEPOT_ENV=${DEPOT_ENV})"
  echo "  would serve  : https://${TS_HOST}/ -> ${TARGET} (tailnet only)"
  echo "  would set    : DEPOT_TS_HOST=${TS_HOST} in the daemon LaunchAgent"
  exit 0
fi

# The real path wires the persistent PROD LaunchAgent; dev has none (it runs in the foreground via
# `make daemon-dev`), so exposing it here would serve a non-persistent port and clobber the prod
# plist. Preview dev with --check; only prod may actually serve.
if [ "$DEPOT_ENV" != prod ]; then
  echo "REFUSING: real serve-setup is prod-only — dev runs in the foreground (make daemon-dev) with" >&2
  echo "no LaunchAgent to wire DEPOT_TS_HOST into. Use --check to preview, or run with DEPOT_ENV=prod." >&2
  exit 2
fi

# --- real configuration (tailnet only; funnel never touched) ---
tailscale serve --bg "${TARGET}"

# Defensive re-assert: `serve` must not have flipped funnel on.
require_funnel_off "after serve"

# Wire DEPOT_TS_HOST into the INSTALLED LaunchAgent (keeps the machine-specific value out of git),
# then restart the daemon so the Origin/Host guard trusts the tailnet host.
PLIST="$HOME/Library/LaunchAgents/com.depot.daemon.plist"
if [ -f "$PLIST" ]; then
  CURRENT_TS_HOST="$(/usr/libexec/PlistBuddy -c "Print :EnvironmentVariables:DEPOT_TS_HOST" "$PLIST" 2>/dev/null || true)"
  if [ "$CURRENT_TS_HOST" != "$TS_HOST" ]; then
    /usr/libexec/PlistBuddy -c "Add :EnvironmentVariables:DEPOT_TS_HOST string ${TS_HOST}" "$PLIST" 2>/dev/null \
      || /usr/libexec/PlistBuddy -c "Set :EnvironmentVariables:DEPOT_TS_HOST ${TS_HOST}" "$PLIST"
    SERVICE="gui/$(id -u)/com.depot.daemon"
    launchctl bootout "$SERVICE" >/dev/null 2>&1 || true
    bootstrap_launch_agent "gui/$(id -u)" "$PLIST"
    echo "set DEPOT_TS_HOST=${TS_HOST} in ${PLIST} and reloaded the daemon"
  else
    echo "DEPOT_TS_HOST=${TS_HOST} is already configured in ${PLIST}"
  fi
  wait_for_daemon "${TARGET}/api/health"
else
  echo "NOTE: ${PLIST} not found — set DEPOT_TS_HOST=${TS_HOST} in the daemon env yourself." >&2
fi

echo "serving https://${TS_HOST}/ -> ${TARGET} on the tailnet (funnel off)"
