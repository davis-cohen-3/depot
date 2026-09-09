#!/usr/bin/env bash
# Regenerate the committed API contract artifacts — the OpenAPI document dumped from the FastAPI
# route models, and the TypeScript payload types generated from it.
#
#   ./scripts/contract-sync.sh          rewrite web/src/api-schema.json + web/src/api-types.ts
#   ./scripts/contract-sync.sh --check  regenerate into a temp dir and fail on ANY difference
#
# The --check form is the gate step: codegen without it prevents nothing, because stale committed
# types keep compiling.
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
web="$root/web"
committed="$web/src"

# A fresh clone or `wt` worktree has no web/node_modules yet.  Without this the generators below
# fail with a bare "No such file or directory" naming a path inside node_modules, which names
# neither the cause nor the remedy.
missing=()
for binary in openapi-typescript prettier; do
  [[ -x "$web/node_modules/.bin/$binary" ]] || missing+=("$binary")
done
if ((${#missing[@]})); then
  echo "contract-sync: web/node_modules is missing ${missing[*]} — run 'make setup' first." >&2
  exit 1
fi

generate() {
  local out="$1"
  mkdir -p "$out"
  uv run --project "$root" python -m depot.daemon.schema "$out/api-schema.json"
  "$web/node_modules/.bin/openapi-typescript" "$out/api-schema.json" -o "$out/api-types.ts"
  {
    printf '/**\n * DO NOT EDIT — generated from the daemon OpenAPI schema (api-schema.json).\n'
    printf ' * Regenerate with: make contract-sync\n */\n'
    cat "$out/api-types.ts"
  } >"$out/api-types.ts.new"
  mv "$out/api-types.ts.new" "$out/api-types.ts"
  # Prettier's config lives with the web app; pass it explicitly so generating into a temp dir
  # outside the repo formats identically and the diff below stays honest.
  "$web/node_modules/.bin/prettier" --config "$web/.prettierrc" --write --log-level warn \
    "$out/api-schema.json" "$out/api-types.ts"
}

if [ "${1:-}" != "--check" ]; then
  generate "$committed"
  echo "→ regenerated $committed/api-schema.json and $committed/api-types.ts"
  exit 0
fi

tmp="$(mktemp -d)"
trap 'rm -rf "$tmp"' EXIT
generate "$tmp" >/dev/null

status=0
for name in api-schema.json api-types.ts; do
  if ! diff -u "$committed/$name" "$tmp/$name" \
    --label "committed/$name" --label "regenerated/$name"; then
    status=1
  fi
done

if [ "$status" -ne 0 ]; then
  echo
  echo "✗ API contract drift: web/src/api-schema.json or web/src/api-types.ts is stale."
  echo "  A route's response model changed without regenerating. Run: make contract-sync"
  exit 1
fi

echo "✓ API contract in sync with the daemon's route models"
