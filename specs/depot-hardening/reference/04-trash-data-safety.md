---
status: superseded        # D3 resolved: warn on dirty git + copy .workspace aside; deps task 01
tier: T3
hotspots: []
---

# 04 · Trash data-safety

> Part of the [workspace lifecycle hardening](./README.md) epic — read its **Shared context**,
> **Epic-level decisions**, and **D3** first. Depends on **task 01** (retire-on-trash).

## Goal
Trashing a workspace can't silently destroy work the user hasn't chosen to discard. Today
`POST .../trash` checks only that no dev server runs, then force-removes the worktree — reproduced
destroying an uncommitted tracked change, an untracked file, and the entire `.workspace/` memory,
returning `{"ok":true}` with no snapshot and no warning. The design specified a git preflight and a
snapshot; neither is implemented.

## Approach
The user's call overrides the design's hard-reject: **warn, don't block** on a dirty git tree — the
user may commit or knowingly lose *git* changes. But `.workspace/` memory is the durable artifact the
feature exists to protect, and is handled separately.

- **Git changes (decided):** the daemon reports whether the worktree is dirty (staged/modified/
  untracked-non-ignored) and whether HEAD is pushed; the web confirm dialog states plainly what will
  be lost (not just "deletes the worktree") and requires an explicit confirm. No forced reject.
- **Memory snapshot (D3 resolved):** always copy `.workspace/` aside to the state dir before
  `--force` (cheap, un-verified copy; not the full SHA-256 manifest, which is deferred).
- **Retire (from task 01):** trash retires the identity so the name is immediately reusable.

Preserve the existing safe ordering: kill verified sessions → run `archive_cmd` (abort on failure)
→ re-check dev-session TOCTOU → `--force` → tombstone. Snapshot goes before `--force`.

## Task decomposition
1. Daemon: compute + return git dirtiness / unpushed-HEAD for a workspace (new field or endpoint) — deps: 01
2. Web: trash confirm dialog surfaces what will be lost; explicit confirm — deps: #1
3. Snapshot `.workspace/` aside before `--force` (copy to state dir) — deps: #1

## Acceptance criteria
- [ ] #1/#2: trashing a **dirty** workspace shows the user the uncommitted state and the fact that
  memory will be removed, and proceeds only on explicit confirm. A **clean, pushed** workspace
  trashes without a scary warning.
- [ ] #3: after trashing, a copy of the workspace's `.workspace/` exists under the state dir.
- [ ] recreate-after-trash still works (task 01 retire); regression test from the review still green.
- [ ] `make check` green.

## Out of scope
- The full design-spec SHA-256 archive/restore/dedup manifest (deferred; see epic Out of scope).
- Changing the reversible "archive" (set-aside) action.

## Risk hotspots touched
- Repo-flagged hotspot: `worktrees.py::remove_worktree` / `force_remove_worktree` sit behind this —
  a failed snapshot or archive hook must **abort** before `--force`, never precede an irreversible
  removal. Engage `reviewer-security` for the data-loss path even though it's not a base hotspot.

## Context pointers
- `src/depot/daemon/app.py` — `trash_workspace:781` (ordering to preserve)
- `src/depot/worktrees.py` — `run_archive_hook:189`, `force_remove_worktree:217`
- `src/depot/daemon/store.py` — `trash_workspace_chats` (task 01 adds retire here)
- `web/src/App.tsx` — `handleTrash:358` (the `window.confirm` to enrich)

## Verification
- gate: `make check`
- `verify-before-done`: replay the review reproduction — create a workspace, dirty it, checkpoint,
  trash — and confirm (a) the user was warned, (b) a `.workspace/` copy survives under the state
  dir, (c) the name is immediately recreatable.
