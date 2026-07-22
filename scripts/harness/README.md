# scripts/harness/ — local-only harness travel

Two executable transfer scripts (not sourced libraries) that move an **uncommitted**
agentic-harness file set between a project's canonical checkout and its git worktrees.

## Why this exists

Some of Davis's projects carry harness material (`.claude/` rules, hooks, config) that is
deliberately **never committed** to that project's repo — personal tooling, not product. Git
worktrees materialize the committed tree only, so a fresh worktree would arrive without the
harness. These scripts make the harness travel with worktrees without a single tracked file.

## The manifest — `.git/info/exclude`

The single source of truth for *what travels* is a marker block in the target repo's shared
`.git/info/exclude`:

```
# >>> agentic-engineering-harness
.claude/
CLAUDE.md
…one path per line…
# <<< agentic-engineering-harness
```

`info/exclude` is shared by every worktree of a repo and is itself untracked — exactly the
properties the harness needs (ignored everywhere, listed once). A repo with no marker block is
"not harnessed"; both scripts detect that and skip gracefully.

## Directions

- **`install.sh` — canonical checkout → worktree (automatic).** Copies each manifest path from
  `$DEPOT_ROOT_PATH` (the canonical checkout) into the worktree (`$1`, default cwd). This runs
  without human involvement: every harnessed project's `projects/<name>/setup.sh` calls it, and
  Depot runs `setup_cmd` on worktree creation.
- **`sync.sh` — worktree → canonical checkout (explicit human promotion).** Copies the manifest
  paths from a worktree back to the canonical checkout, derived from the shared git object
  store (`git rev-parse --git-common-dir`), so it needs no Depot env vars. Run it **by hand**
  when harness improvements made inside a worktree should propagate to future worktrees.
  Nothing ever syncs back automatically.

## Not `.workspace/` memory

This mechanism moves harness/tooling files only. `.workspace/` (portable workspace memory) is
owned and initialized by Depot itself (`src/depot/workspace/`); project setup scripts and these
scripts must not create or touch it.

## Requirements

- `install.sh` needs `DEPOT_ROOT_PATH` (Depot exports it to every setup/dev/archive command)
  and a worktree as `$1` or cwd.
- `sync.sh` only needs to run from (or be pointed at) a git worktree.
- Both are macOS `/bin/bash` 3.2-compatible (no `mapfile`).
- Project setup scripts live in this repo (`projects/<name>/setup.sh`), so they invoke
  `install.sh` relative to their own location —
  `"$SCRIPT_DIR/../../scripts/harness/install.sh"` — which keeps the Depot checkout's absolute
  path out of the scripts. There is deliberately no `depot harness` CLI surface: the `depot`
  executable lives in this repo's virtualenv and is not on PATH inside target-project
  worktrees, so the script path *is* the stable invocation.

## Failure and safety behavior

Both scripts run `set -euo pipefail` and are copy-only (`cp -R`): they never delete, never
touch git state, never write tracked files. Both no-op with a message when the repo has no
manifest, and both refuse to copy a checkout onto itself. `install.sh` reports
copied/missing-in-canonical counts; `sync.sh` reports and skips paths absent from the
worktree.
