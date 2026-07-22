#!/bin/bash
# Depot workspace setup for smoke-screen. Depot runs this with cwd = the worktree root.
# - Symlinks .env files from the canonical local checkout
# - Installs npm dependencies (workspaces — root install hydrates everything)
# Idempotent: safe to re-run.

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_ROOT="$(pwd)"

# Canonical .env source. Depot sets DEPOT_ROOT_PATH to the project's canonical checkout.
SMOKE_ENV_ROOT="${SMOKE_ENV_ROOT:-${DEPOT_ROOT_PATH:-/Users/daviscohen/smoke/code/smoke-screen}}"

echo "=== Smoke-screen workspace setup ==="
echo "Project root: $PROJECT_ROOT"
echo "Env root:     $SMOKE_ENV_ROOT"
echo ""

echo "1. Symlinking .env files..."
symlink_env() {
  local rel_path="$1"
  local src="$SMOKE_ENV_ROOT/$rel_path/.env"
  local dst="$PROJECT_ROOT/$rel_path/.env"

  if [ -L "$dst" ] || [ -e "$dst" ]; then
    echo "   $rel_path/.env exists — skipping"
    return
  fi
  if [ ! -f "$src" ]; then
    echo "   WARN: $src not found — provide it and re-run setup."
    return
  fi
  ln -s "$src" "$dst"
  echo "   Linked $rel_path/.env -> $src"
}
symlink_env "services/api"
symlink_env "apps/smoke-web"
symlink_env "apps/smoke-admin"

echo ""
echo "2. Installing npm dependencies..."
npm install

echo ""
echo "3. Installing local harness (skips if repo not harnessed)..."
"$SCRIPT_DIR/../../scripts/harness/install.sh"

echo ""
echo "=== Setup complete ==="
echo "Run dev server from Depot (r on this worktree)."
