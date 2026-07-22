# Data model — portable memory vs operational state

Two stores with opposite lifetimes (ADR 0001). **Portable workspace memory** lives inside the
worktree and travels with the checkout. **Operational state** is machine-local SQLite the
daemon can rebuild its view from at any boot. Neither is ever committed.

## Portable — `.workspace/` (per worktree)

Owned by `src/depot/workspace/`; created by `depot workspace init` / the daemon's
create-workspace flow — **project setup scripts never create or touch it**. Self-ignored via
the repo's shared `.git/info/exclude`.

```
.workspace/
├── workspace.md          the map: YAML frontmatter (schema, workspace_id, state,
│                         created_at, updated_at) + sections (Objective, Active documents,
│                         Current position, Next milestone, Blockers, Recent records)
├── scoping/              brief.md · thoughts.md · research.md
├── spec/                 requirements.md · design.md · plan.md
├── history/              <timestamp>-<checkpoint|decision|handoff>-<uuid>.md, append-only
└── artifacts/            free-form files
```

Templates are embedded in `codec.py`; section *bodies* are opaque free Markdown (ADR 0003 —
tools parse frontmatter + section boundaries only). `state` moves
active → blocked / completed / abandoned. History records are written with `O_EXCL` (never
overwritten); `workspace.md` updates are atomic (temp + fsync + replace) under a per-workspace
fcntl lock (`<state_dir>/workspace-locks/<sha256(workspace_id)>.lock`).

## Machine-local — `depot.db` (per environment, in the state dir)

Owned by `src/depot/daemon/store.py`:

| Table | Holds |
|---|---|
| `workspaces` | The durable **workspace registry**: `id` (UUID), project, name, repo/worktree paths, parent links, `registered_at` / `initialized_at` / `set_aside_at` / `retired_at`, setup_override. |
| `chats` | One row per launched chat: id, project/workspace, profile, tmux_session, `workspace_id`, `created_at` / `closed_at` / `trashed_at` (tombstone — rows are never deleted). |
| `transitions` | Chat state history from the monitor (running / idle / needs-input / done / crashed). |
| `notified` | Push-notification dedup per (chat, state). |
| `pending_seeds` | Queued prompt for `send_keys` profiles, delivered when the session is ready. |
| `archived_workspaces` | The reversible archived flag per (project, workspace). |
| `setup_runs` | Setup executions: workspace_id, command, status, exit code, timestamps, and a log path under `<state_dir>/setup/<workspace_id>/`. |

Partial unique indices enforce **live** uniqueness: one non-retired row per (project, name)
and per worktree path — retirement (`retired_at`) frees the slot instead of deleting history.

## Ownership and identity invariants

- **`workspace_id` is the identity**, recorded twice: in `.workspace/workspace.md`
  (portable) and in the `workspaces` registry row (machine-local). `identity.py` classifies
  the alignment: `aligned` · `conflict` · `memory-unregistered` · `registry-only` ·
  `invalid-memory` · `duplicate-id` · `unregistered`. `depot workspace repair` previews the
  reconciling action and applies it only with `--apply` and only when safe.
- **Chats belong to workspaces** via `chats.workspace_id`; trashing a workspace kills its
  sessions (guarded by the `@depot_chat_id` tag) *before* stamping tombstones, so no live
  session is ever stranded by a dead row.
- **Checkpoint authorship:** a chat writing a checkpoint must prove it is the workspace's
  actor — `DEPOT_CHAT_ID` + `DEPOT_WORKSPACE_ID` are checked against the registry
  (`require_actor`); humans checkpoint as `human:<user>`. Checkpoints are optimistic-locked
  on `expected_updated_at`.
- **tmux is a source of truth too:** boot reconciliation trusts live sessions (matched by
  tag) over stale rows, and adopts untagged/unknown live sessions rather than killing them.
