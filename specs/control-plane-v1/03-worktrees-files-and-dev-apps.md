<!-- Sub-spec of ./README.md. One build run; depends on 01 and 02. -->
---
status: ready
tier: T3
hotspots: [destructive-lifecycle, path-traversal, process-lifecycle]
---

# 03 · Operate Git worktrees, files, diffs, and dev applications

> Part of the [Depot control-plane V1](./README.md) epic. **Depends on [01](./01-session-state-and-tree.md)**
> and **[02](./02-opaque-launchers-and-tmux.md)**.

## Goal

Make the worktree itself the primary control-room target. Git operations, read-only files/diffs,
and persistent dev applications work without semantic workspace identity or project harness travel.

## Approach

1. Keep `worktrees.discover`, branch allowlisting, Git status, `git worktree add`, and guarded
   removal. Worktree creation accepts project, branch, and optional base; it does not accept title,
   objective, parent, setup override, or workspace identity.
2. Remove automatic setup execution from worktree creation. Do not invoke `setup_cmd`,
   `archive_cmd`, `scripts/harness/*`, or any `.workspace` writer. Existing project scripts remain
   user-owned files outside this epic and are not deleted.
3. Keep trash as one explicit destructive Git operation. Require a confirmation payload, resolve
   the target from the configured Git worktree list, report dirty state, block when a live tagged dev
   session exists, kill only matching Depot sessions, and call `git worktree remove --force` only
   after all guards pass. Do not snapshot `.workspace/`, write tombstones, retire semantic IDs, or
   run an archive hook. Reversible archive/unarchive is not implemented.
4. Keep the read-only diff parser, worktree-root confinement, symlink rejection, and Markdown/plain
   text artifact reader. Optional `.workspace/mission.md`, `thoughts.md`, `plan.md`, or arbitrary
   history files are ordinary paths: show them when explicitly requested, hide them when absent,
   and never validate their names or headings.
5. Keep `dev_cmd`, deterministic `DEPOT_PORT`, `single_instance`, the `@depot_dev` tag, and tmux
   persistence. Dev apps use the same terminal bridge as sessions but expose only generic live,
   exited, or missing process state. They never enter the classifier or notification pipeline.
6. Remove `setup_cmd` and `archive_cmd` from browser-facing projections and the active project model.
   Legacy local YAML values are ignored, never executed, and never returned to the browser.

## Task decomposition

1. Simplify worktree create/remove and remove setup/archive invocation — depends on 01 and 02.
2. Rework trash guards and session cleanup with dirty-state and dev-session tests — depends on #1.
3. Preserve and expose confined file/diff reads, including optional `.workspace` files — depends on
   #1.
4. Rework dev-app start/stop/tree projection around tmux truth — depends on #1 and #2.

## Acceptance criteria

- [ ] A fresh Git worktree is usable immediately without `.workspace/`, title, objective, setup run,
      or registration row.
- [ ] A create request cannot execute a setup or harness-travel command and no Depot code path
      writes `.workspace/` or `.git/info/exclude` for workspace memory.
- [ ] Dirty worktrees report the dirty condition before trash; missing confirmation, uncertain Git
      ownership, a live matching dev session, or a failed guarded session kill prevents force
      removal.
- [ ] Successful trash removes the exact Git worktree and cleans only matching Depot session
      metadata; no memory snapshot, semantic tombstone, or archive row is created.
- [ ] `../`, absolute, and symlink-escape file requests are rejected; valid Markdown and plaintext
      files render; absent or unfamiliar `.workspace` files do not make the worktree invalid.
- [ ] A dev app survives daemon restart, exposes its deterministic port, respects
      `single_instance`, and is attachable as a normal terminal without classifier state.
- [ ] PR and archive controls are absent from the V1 API/tree projection.
- [ ] Targeted worktree, trash, diff, artifact, confinement, and dev-app tests pass, followed by
      `make check`.

## Out of scope

- Semantic workspace files, setup-run persistence, archive/restore/fork, PR operations, and
  provider/harness workflows.
- Inline diff comments, file editing, or a cross-branch PR diff.

## Risk hotspots touched

- **destructive-lifecycle:** force removal must remain last and guarded.
- **path-traversal:** every file path remains confined to the selected worktree.
- **process-lifecycle:** dev-session detection and removal must handle daemon/session races safely.

## Context pointers

- `src/depot/worktrees.py` — Git worktree operations and current harness env/archive hook.
- `src/depot/daemon/app.py` — create, trash, file, diff, and dev routes.
- `src/depot/daemon/diff.py`, `artifacts.py`, `confine.py` — read-only safety seams.
- `src/depot/daemon/dev_servers.py`, `ports.py`, `tmux.py` — dev-app runtime.
- `tests/test_worktrees.py`, `tests/test_daemon_diff.py`, `tests/test_daemon_artifacts.py`,
  `tests/test_daemon_confine.py`, and `tests/test_dev_servers.py`.

## Verification

Use a disposable Git fixture with dirty, clean, missing, symlink, and concurrent-session cases.
Exercise create → inspect → diff/file → start dev app → restart daemon → guarded trash. Record that
no `.workspace` bytes or harness-travel files were created or copied. Run `make check`.
