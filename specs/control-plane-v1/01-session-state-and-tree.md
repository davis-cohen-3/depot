<!-- Sub-spec of ./README.md. One build run; shared decisions live in the epic index. -->
---
status: ready
tier: T3
hotspots: [migrations]
---

# 01 · Establish the session state and tree contract

> Part of the [Depot control-plane V1](./README.md) epic. Read its source of truth, resolved
> decisions, domain model, and canonical surface first.

## Goal

Replace semantic workspace identity with a minimal operational session registry and make
`GET /api/tree` a live projection of Git worktrees, tagged tmux sessions, and that registry.
Multiple sessions in one worktree and tagged sessions with no known worktree must be representable
without inventing `.workspace/` state.

## Approach

1. Add a frozen `Session` value object with exactly the epic fields: stable ID, project, worktree,
   tmux session, launcher, provider metadata, kind, created time, closed time, and last-seen time.
   Do not include `workspace_id`, objective, checkpoint, transcript, or semantic state history.
2. Use the existing SQLite `chats` table as the first migration substrate rather than creating a
   second competing registry. Add only the missing operational columns (`provider`, `kind`, and
   `last_seen_at`) with additive migration. Keep old `workspace_id` and `trashed_at` columns
   readable only by the migration layer, then stop all behavior from using them.
3. Leave legacy tables (`workspaces`, `transitions`, `notified`, `pending_seeds`, and
   `archived_workspaces`) physically intact during this task if that avoids destructive migration;
   no new code may write them. Task 05 removes their consumers and decides safe cleanup.
4. Reconcile live tmux sessions by `@depot_session_id` and `@depot_kind` (`agent` or `terminal`).
   Read old `@depot_chat_id` tags during migration and adopt them without killing or requiring a
   workspace identity. Unknown live tagged sessions become visible under `unassigned_sessions`.
5. Rebuild the tree from configured projects plus `worktrees.discover(project)`, live tmux tags,
   and session rows. A worktree is never filtered because `.workspace/` is absent or unfamiliar.
6. Remove tree fields whose only purpose is the old model: `workspace_id`, `memory_initialized`,
   `setup`, `archived`, `profile_statuses`, provider executable status, and classifier state.
   Use `sessions` and generic live process state instead.

## Task decomposition

1. Add the `Session` value object and additive SQLite columns — no external dependencies.
2. Update store CRUD, legacy-row migration, and reconciliation — depends on #1.
3. Rebuild the tree projection and response types — depends on #2.
4. Update daemon store/reconcile/app tests and add multi-session/orphan-session fixtures — depends
   on #2 and #3.

## Acceptance criteria

- [ ] A fresh state directory stores and returns two sessions attached to the same worktree without
      uniqueness conflicts.
- [ ] An existing database containing `workspace_id`, transitions, and archived rows opens without
      error; tree generation does not require any of them and does not write new semantic rows.
- [ ] A live session with the new tag appears in its worktree; a live tagged session with no row or
      no known project appears under `unassigned_sessions` and is not killed.
- [ ] A worktree with no `.workspace/` directory appears as usable, with Git status and sessions.
- [ ] The tree response contains no memory, objective, setup, archive, provider-executable, or
      classifier fields.
- [ ] A daemon restart reconciles live sessions without creating duplicate rows or losing stable
      session IDs.
- [ ] Targeted daemon store, reconcile, and tree tests pass, followed by `make check`.

## Out of scope

- Launcher command behavior, automatic seeding, terminal bridging changes, and provider resolution
  (task 02).
- Worktree mutation, file/diff views, and dev apps (task 03).
- Deleting old workspace/classifier modules or physical legacy tables (task 05).

## Risk hotspots touched

- **migrations:** additive columns only; no broad delete or table rewrite.
- **process-lifecycle:** reconciliation must never kill an unknown live tagged session.

## Context pointers

- `src/depot/daemon/store.py` — current schema and CRUD.
- `src/depot/daemon/reconcile.py` — current tmux/SQLite reconciliation.
- `src/depot/daemon/app.py` — current tree projection.
- `src/depot/daemon/tmux.py` — session tags and live session enumeration.
- `tests/test_daemon_store.py`, `tests/test_daemon_reconcile.py`, `tests/test_daemon_app.py` —
  highest-value existing seams.

## Verification

Run the targeted store/reconcile/tree tests with fresh and legacy SQLite fixtures, then run
`make check`. Include the exact tree JSON for a worktree with no `.workspace/` and two concurrent
sessions in the build report.
