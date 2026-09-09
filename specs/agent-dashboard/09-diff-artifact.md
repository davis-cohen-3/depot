---
status: superseded
tier: T3
hotspots: [path-traversal]
---

# 09 · Diff viewer + artifact viewer (the chrome)

> Part of the [agent-dashboard epic](./README.md). **Depends on [04](./04-web-shell.md).**
> May run in parallel with 05/06, 07, 08.

## Goal
Read-only chrome beside the terminals: per-workspace git diff, and rendered markdown for
plan/spec artifacts in the worktree.

## Approach (resolved at the epic level)
`GET /api/workspaces/{p}/{w}/diff` → `git diff` (+ `--stat`, and untracked-file listing) parsed
server-side into a JSON file-list + hunks; UI renders with a lightweight diff component (no
inline comments in v1 — named fast-follow). `GET .../file?path=` returns file content for the
markdown viewer — **worktree-root confinement is the hotspot**: resolve + verify the realpath is
under the worktree, reject symlink escapes, allowlist rendering to markdown/plaintext. Both are
read-only endpoints; no write path exists in this task.

## Task decomposition
1. Diff endpoint + parser (unit-tested on fixture repos).
2. File endpoint with confinement tests (traversal attempts, symlink escape) — deps: #1 shares
   plumbing.
3. UI: diff pane + markdown pane, openable per workspace next to terminal panes — deps: #1, #2.

## Acceptance criteria
- [ ] A dirty worktree's diff renders per-file with hunks; refresh reflects new edits.
- [ ] `../`, absolute-path, and symlink-escape requests are rejected — tests prove it.
- [ ] A `specs/<slug>/spec.md` in a worktree renders as formatted markdown in a pane.
- [ ] `make check` green.

## Out of scope
Inline diff comments → agent (fast-follow); write/edit of any file; PR-level (cross-branch)
diffs — v1 is working-tree diff only.

## Context pointers
- Epic README: API surface; security-posture decision (these endpoints ride the same
  Origin/Host middleware).

## Verification
Gate + walkthrough on a real dirty worktree incl. traversal-attempt curls (verify-before-done).
