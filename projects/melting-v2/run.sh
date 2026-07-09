#!/bin/bash
# Depot dev server for melting-v2. Depot runs this with cwd = the worktree root.
set -e
exec npx npm-run-all --parallel dev:api dev:web
