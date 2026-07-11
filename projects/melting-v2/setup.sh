#!/bin/bash
# Depot workspace setup for melting-v2. Depot runs this with cwd = the worktree root.
set -e
make setup

# Install the local-only harness into this worktree (skips if repo not harnessed).
"$HOME/dev/depot/lib/install-harness.sh"
