#!/bin/bash
# Depot dev runner for smoke-screen.
# Web/admin are pinned to 3000/3001 because Google OAuth's redirect_uri
# allowlist is registered for those origins — running Vite on a dynamic port
# breaks login. API floats per-workspace via $DEPOT_PORT. Implication:
# single_instance: true in Depot's registry — only one workspace runs the dev UI at a time (--strictPort enforces it).
# Shell env vars override .env values for both the API (dotenv: no-overwrite)
# and Vite (Vite respects existing process.env.VITE_*).

set -e
# Depot runs this with cwd = the worktree root.

API_PORT="${DEPOT_PORT:-3567}"
WEB_PORT=3000
ADMIN_PORT=3001

API_URL="http://localhost:$API_PORT"
WS_URL="ws://localhost:$API_PORT"
WEB_URL="http://localhost:$WEB_PORT"
ADMIN_URL_VAL="http://localhost:$ADMIN_PORT"

echo "=== smoke-screen dev ==="
echo "  API:   $API_URL"
echo "  Web:   $WEB_URL"
echo "  Admin: $ADMIN_URL_VAL"
echo ""

# Schema package needs to be built before API/apps that import its compiled output.
npm run build:schema

kill_tree() {
  local pid=$1
  for child in $(pgrep -P "$pid" 2>/dev/null); do
    kill_tree "$child"
  done
  kill -TERM "$pid" 2>/dev/null || true
}

cleanup() {
  echo ""
  echo "Shutting down..."
  for pid in $(jobs -p); do
    kill_tree "$pid"
  done
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

# API — Express. PORT/API_BASE_URL/FRONTEND_URL/ADMIN_URL override .env via shell.
# API_BASE_URL is needed so LocalAttachmentStore generates upload/download URLs
# against the per-workspace API port (not the hardcoded :3567 default).
(
  cd services/api
  PORT="$API_PORT" \
  API_BASE_URL="$API_URL" \
  FRONTEND_URL="$WEB_URL" \
  ADMIN_URL="$ADMIN_URL_VAL" \
  npm run dev
) &

# Web — Vite. --port overrides vite.config.ts; --strictPort fails fast on collisions.
(
  cd apps/smoke-web
  VITE_API_URL="$API_URL" \
  VITE_WS_URL="$WS_URL" \
  npx vite --port "$WEB_PORT" --strictPort
) &

# Admin — Vite. Same pattern.
(
  cd apps/smoke-admin
  VITE_API_URL="$API_URL" \
  npx vite --port "$ADMIN_PORT" --strictPort
) &

wait
