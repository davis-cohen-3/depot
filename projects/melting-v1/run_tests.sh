#!/bin/bash
# Run Tests. Depot runs this with cwd = the worktree root.

mkdir -p logs
./tests/run_tests.sh "$@"
