---
status: superseded
tier: T3
hotspots: []
---

# 02 · State store + chat manifest + boot reconciliation

> Part of the [agent-dashboard epic](./README.md). **Depends on [01](./01-daemon-skeleton.md).**

## Goal
SQLite-backed manifest of chats, reconciled against live tmux sessions at every daemon boot —
the mechanism that makes "chats survive anything" true rather than claimed.

## Approach (resolved at the epic level)
Stdlib `sqlite3`, one file `<state-dir>/depot.db`, single-writer (the daemon), tiny schema:

```sql
CREATE TABLE chats (
  id TEXT PRIMARY KEY,            -- uuid4; mirrored in tmux session option @depot_chat_id
  project TEXT NOT NULL, workspace TEXT NOT NULL, profile TEXT NOT NULL,
  tmux_session TEXT NOT NULL,     -- e.g. chat-1a2b3c4d
  created_at TEXT NOT NULL, closed_at TEXT
);
CREATE TABLE transitions (chat_id TEXT NOT NULL, state TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE notified (chat_id TEXT NOT NULL, state TEXT NOT NULL, sent_at TEXT NOT NULL);
```

Reconciliation at boot (old cockpit-spec task 1.1 semantics, relocated): list sessions on the
depot socket, read `@depot_chat_id` off each; manifest rows with no live session → `closed_at`
stamped; live tagged sessions missing from the manifest → adopted as untracked chats (row created
with what tmux knows); untagged sessions are left alone (not Depot's).

## Task decomposition
1. Schema + migration-on-boot (idempotent `CREATE TABLE IF NOT EXISTS`) + typed accessors.
2. Reconciliation routine wired into daemon boot — deps: #1.
3. `GET /api/tree`: projects (registry) → workspaces (`worktrees.discover`) → chats (manifest,
   joined to live tmux state) — deps: #2.

## Acceptance criteria
- [ ] Kill daemon mid-flight with N live chats → restart → all N re-matched by `@depot_chat_id`
      (not by session name); a manually-killed session shows `closed_at`; a hand-created tagged
      session is adopted. Test with a scripted tmux fixture.
- [ ] `/api/tree` returns the full hierarchy for the real registry.
- [ ] `make check` green.

## Out of scope
Launching chats (05), state classification (06 — `transitions` stays empty for now).

## Context pointers
- Epic README: SQLite-is-not-the-ledger boundary (CC-3), tmux naming conventions.
- `src/depot/worktrees.py::discover` — reused unchanged.

## Verification
Gate + manual: create tagged sessions by hand on `depot-dev`, boot daemon, inspect
`/api/tree` and the db (verify-before-done).
