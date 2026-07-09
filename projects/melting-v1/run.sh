#!/bin/bash
# Depot wrapper — starts full dev stack with MCP tunnel.
# Delegates to run_dev_server.sh which handles ports, scraper, and tunnel.

set -e
# Depot runs this with cwd = the worktree root.

# Pass Depot's dynamic port if available
PORT_FLAG=""
if [ -n "${DEPOT_PORT:-}" ]; then
    PORT_FLAG="--port $DEPOT_PORT"
fi

exec ./scripts/run_dev_server.sh --with-scraper --with-tunnel --mcp-dev $PORT_FLAG
