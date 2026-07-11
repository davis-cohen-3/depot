#!/bin/bash
# install-harness.sh — copy the local-only agentic harness from the canonical
# checkout ($DEPOT_ROOT_PATH) into a freshly-created worktree, so the harness
# "travels" without ever being committed.
#
# The manifest of what travels is the marked block in the shared .git/info/exclude
# (single source of truth). Ported from the Conductor-era .conductor/install-harness.local.sh
# (CONDUCTOR_ROOT_PATH -> DEPOT_ROOT_PATH). Safe to call from every project's setup.sh:
# it skips gracefully when a repo has no harness manifest (not every project is harnessed).
#
# Pure POSIX-ish bash — no `mapfile` (absent in macOS /bin/bash 3.2).
set -euo pipefail

ROOT="${DEPOT_ROOT_PATH:?DEPOT_ROOT_PATH not set}"
WS="${1:-$PWD}"

# Never copy onto the canonical checkout itself.
if [ "$(cd "$ROOT" && pwd)" = "$(cd "$WS" && pwd)" ]; then
  echo "[harness] worktree == canonical checkout; nothing to copy."
  exit 0
fi

EXCL="$(git -C "$WS" rev-parse --git-path info/exclude 2>/dev/null || true)"
[ -n "$EXCL" ] && [ -f "$EXCL" ] || { echo "[harness] no info/exclude — skipping (repo not harnessed)"; exit 0; }

# Pull the per-worktree harness paths out of the marker block.
manifest="$(awk '
  /# >>> agentic-engineering-harness/ {f=1; next}
  /# <<< agentic-engineering-harness/ {f=0}
  f
' "$EXCL" | grep -vE '^[[:space:]]*#' | grep -vE '^[[:space:]]*$' || true)"

if [ -z "$manifest" ]; then
  echo "[harness] no harness manifest in $EXCL — skipping (repo not harnessed)"
  exit 0
fi

echo "[harness] installing harness from $ROOT into $WS"
copied=0; missing=0
while IFS= read -r raw; do
  [ -n "$raw" ] || continue
  p="${raw%/}"                       # strip trailing slash (dirs)
  src="$ROOT/$p"
  if [ ! -e "$src" ]; then
    echo "[harness]   missing in canonical, skipped: $p"
    missing=$((missing + 1))
    continue
  fi
  mkdir -p "$WS/$(dirname "$p")"
  cp -R "$src" "$WS/$(dirname "$p")/"
  copied=$((copied + 1))
done <<EOF
$manifest
EOF

echo "[harness] done — $copied copied, $missing missing. (canonical: $ROOT)"
