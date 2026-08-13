#!/bin/zsh
# Depot archive script for melting. Depot runs this with cwd = the worktree root,
# right before `git worktree remove`, with DEPOT_WORKSPACE_NAME set.
#
# It cleans up external resources and removes large regeneratable directories
# to speed up the archive process.
#
# NOTE: DEPOT_PORT here is the port the last Depot-started dev run actually bound
# (recorded at start), falling back to the deterministic seed when no run was
# recorded. The pkill below falls back to matching any cloudflared tunnel if
# DEPOT_PORT is unset — broader than per-workspace scoping.

# ===================
# External Resources
# ===================

# Clean up tunnel log. run_dev_server.sh names it by the full branch with slashes
# flattened to underscores (feat/foo -> feat_foo), while DEPOT_WORKSPACE_NAME is only
# the last segment — derive the branch name the same way, keeping the old name as a
# fallback for logs written before this convention.
BRANCH=$(git rev-parse --abbrev-ref HEAD 2>/dev/null)
rm -f "/tmp/cloudflared_mcp_${BRANCH//\//_}.log" "/tmp/cloudflared_mcp_$DEPOT_WORKSPACE_NAME.log"

# Kill any lingering cloudflared tunnels for this workspace
pkill -f "cloudflared.*tunnel.*$DEPOT_PORT" 2>/dev/null || true

# Remove melting from Claude Desktop MCP config
python3 -c "
import json
import os
config_path = os.path.expanduser('~/Library/Application Support/Claude/claude_desktop_config.json')
if os.path.exists(config_path):
    with open(config_path, 'r') as f:
        config = json.load(f)
    if 'mcpServers' in config and 'melting' in config['mcpServers']:
        del config['mcpServers']['melting']
        with open(config_path, 'w') as f:
            json.dump(config, f, indent=2)
"

# ===================
# Large Directories (speeds up archive)
# ===================

# Remove node_modules (large, regeneratable with npm install)
rm -rf frontend/node_modules/

# Remove Python virtual environments (regeneratable)
rm -rf venv/
rm -rf services/scraper-v2/.venv/
rm -rf services/scraper-v2/venv/

# Remove logs (workspace-specific, not committed)
rm -rf logs/
