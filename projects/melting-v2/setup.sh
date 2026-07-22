#!/bin/bash
# Depot workspace setup for melting-v2. Depot runs this with cwd = the worktree root.
set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

make setup

# Install the local-only harness into this worktree (skips if repo not harnessed).
"$SCRIPT_DIR/../../scripts/harness/install.sh"
