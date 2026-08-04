<!-- Sub-spec of ./README.md. One build run; depends on 01–04. -->
---
status: ready
tier: T3
hotspots: [migrations, deletion, outbound-send]
---

# 05 · Remove the semantic workspace and provider-workflow subsystems

> Part of the [Depot control-plane V1](./README.md) epic. **Depends on [01](./01-session-state-and-tree.md)**
> through **[04](./04-control-room-web-cutover.md)**. This task deletes old ownership after all
> replacement consumers are live.

## Goal

Remove dead semantic and provider-specific machinery so the old Agent OS boundary cannot quietly
return through an unused route, import, database write, or UI component.

## Approach

1. Delete the Depot-owned `src/depot/workspace/` package and all semantic imports after replacing
   optional file rendering with the ordinary confined file reader. Remove workspace initialization,
   registration, repair, orientation, validation, checkpoint, and history CLI commands.
2. Remove daemon memory routes/models, workspace identity locks/resolvers, setup-run state, memory
   projections, and doctor diagnostics that classify memory alignment. A missing or unfamiliar
   `.workspace` is never a daemon error.
3. Remove active uses of the semantic SQLite tables and their reconciliation/archive GC paths.
   Preserve legacy columns/tables only when needed to open an existing local database safely; add a
   one-time diagnostic or migration note, not a semantic compatibility mode.
4. Delete provider adapters and executable resolution from the runtime. Remove `agent` classifier
   gating, orientation modes, seed modes, prompt-pattern classifiers, monitor startup, transition
   persistence, notification deduplication, and ntfy emission from V1.
5. Remove classifier, monitor, and notification UI/API dependencies. The only remaining process
   state is generic (`live`, `exited`, `missing`); no `needs-input`, `done`, or provider prompt
   state is computed.
6. Remove archive/unarchive and PR endpoints/UI. Keep `pr_status.py` only if leaving an isolated
   future module avoids unrelated churn; it must have no V1 import path or tree projection.
7. Remove the old harness-travel environment contract and all Depot references to
   `scripts/harness`. Do not modify or delete project-owned harness scripts as part of this task.

## Task decomposition

1. Remove CLI and daemon workspace-memory routes after frontend cutover — depends on 04.
2. Remove workspace identity/service/codec/validator imports and tests — depends on #1.
3. Remove semantic store/reconcile/archive/setup consumers and dead migration behavior — depends on
   #2.
4. Remove provider registry, classifier, monitor, notification, and their UI/test dependencies —
   depends on #3.
5. Remove archive/PR/setup routes and verify no old surface remains — depends on #4.

## Acceptance criteria

- [ ] `depot workspace init`, `register`, `repair`, `orient`, `validate`, `checkpoint`, and
      `history` no longer exist or mutate repository files.
- [ ] No daemon route initializes, validates, repairs, checkpoints, or requires `.workspace/`.
- [ ] No production import references `WorkspaceService`, `WorkspaceIdentityResolver`,
      `parse_workspace`, `validate_workspace`, `ProviderRegistry`, `classify`, `Monitor`, or
      `notify`.
- [ ] No V1 SQLite write targets `workspaces`, `transitions`, `notified`, `pending_seeds`,
      `archived_workspaces`, or `setup_runs`.
- [ ] No tree/API/UI response contains semantic workspace IDs, memory state, objectives,
      checkpoints, archive state, PR state, provider executable status, or classifier state.
- [ ] A repository-wide search finds no Depot-owned harness-travel invocation or
      `DEPOT_ROOT_PATH`/`DEPOT_WORKSPACE_NAME` injection.
- [ ] Obsolete workspace/provider/classifier tests are removed or rewritten around the new contract;
      remaining store, launch, terminal, worktree, file, dev, and PWA tests pass.
- [ ] `make check` is green.

## Out of scope

- Replacing deferred features with new abstractions.
- Deleting user-owned `.workspace/` files, project setup scripts, or harness material.
- Rewriting Git, tmux, file confinement, terminal bridge, or dev-app functionality that passed
  tasks 01–04.

## Risk hotspots touched

- **migrations:** preserve the ability to open existing local state while eliminating semantic
  writes.
- **deletion:** prove every deleted import/route/test has a replacement or is intentionally deferred.
- **outbound-send:** notification removal must not leave background tasks or unhandled exceptions.

## Context pointers

- `src/depot/workspace/` — package to remove.
- `src/depot/cli.py`, `src/depot/doctor.py` — semantic CLI and diagnostics.
- `src/depot/daemon/app.py`, `launch.py`, `store.py`, `reconcile.py` — semantic consumers.
- `src/depot/providers.py`, `daemon/classify.py`, `monitor.py`, `notify.py` — provider workflow
  machinery.
- `tests/test_workspace_*.py`, `tests/test_providers.py`, `tests/test_daemon_classify.py`,
  `tests/test_daemon_monitor.py`, and `tests/test_daemon_notify.py` — remove or rewrite only after
  replacement coverage exists.

## Verification

Run targeted tests before deletion and after deletion. Use `rg` to prove no runtime imports or
routes remain, inspect the resulting tree/API shape, open an existing legacy state directory, and
run `make check`. Do not claim completion from a clean import alone; exercise a real launch, attach,
file read, diff, dev app, and worktree removal after cleanup.
