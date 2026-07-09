#!/bin/bash
# Depot archive script for smoke-screen. Depot runs this with cwd = the worktree root,
# right before `git worktree remove`.
# Removes large regeneratable directories so the workspace archives quickly.
# `setup.sh` rebuilds everything via `npm install` if the workspace is restored.

set -e

echo "=== smoke-screen archive ==="

# node_modules — hoisted to root + per-workspace pockets. ~939MB total.
rm -rf node_modules
rm -rf services/*/node_modules
rm -rf apps/*/node_modules
rm -rf packages/*/node_modules

# Build outputs.
rm -rf services/*/dist
rm -rf apps/*/dist
rm -rf packages/*/dist

echo "Archive cleanup complete."
