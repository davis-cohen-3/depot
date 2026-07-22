#!/bin/bash
# sync.sh — the reverse of install.sh: copy the harness FROM the current worktree
# BACK to the canonical checkout, so improvements you make in a worktree propagate
# to every worktree created afterward. Promotion is always explicit — nothing runs
# this automatically; see README.md next to this script.
#
# Run from inside the worktree whose harness you want to promote:
#   <depot checkout>/scripts/harness/sync.sh   (or pass a worktree path as $1)
#
# The canonical checkout is derived from the shared git object store
# (git-common-dir/..), so this needs no Depot env vars.
set -euo pipefail

SRC="${1:-$PWD}"
ROOT="$(git -C "$SRC" rev-parse --git-common-dir)"; ROOT="$(cd "$ROOT/.." && pwd)"

if [ "$(cd "$ROOT" && pwd)" = "$(cd "$SRC" && pwd)" ]; then
  echo "[harness] source IS the canonical checkout — nothing to sync."
  exit 0
fi

EXCL="$(git -C "$SRC" rev-parse --git-path info/exclude)"
manifest="$(awk '
  /# >>> agentic-engineering-harness/ {f=1; next}
  /# <<< agentic-engineering-harness/ {f=0}
  f
' "$EXCL" | grep -vE '^[[:space:]]*#' | grep -vE '^[[:space:]]*$' || true)"
[ -n "$manifest" ] || { echo "[harness] no harness manifest in $EXCL — nothing to sync"; exit 0; }

echo "[harness] syncing harness from $SRC -> canonical $ROOT"
copied=0
while IFS= read -r raw; do
  [ -n "$raw" ] || continue
  p="${raw%/}"
  [ -e "$SRC/$p" ] || { echo "[harness]   not in worktree, skipped: $p"; continue; }
  mkdir -p "$ROOT/$(dirname "$p")"
  cp -R "$SRC/$p" "$ROOT/$(dirname "$p")/"
  copied=$((copied + 1))
done <<EOF
$manifest
EOF
echo "[harness] synced $copied paths to canonical."
