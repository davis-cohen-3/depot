---
status: ready
tier: T3
hotspots: [migrations, destructive-lifecycle, process-lifecycle, auth, path-traversal]
---

# Epic: Depot control-plane V1

This is the replacement implementation brief for the approved control-plane reset. It supersedes
the implementation direction in `specs/workspace-memory-v1/` and re-scopes
`specs/agent-dashboard/`. Read this index before executing any sub-spec; each sub-spec is one
build-run-sized change and is ordered below.

## Source of truth

- [Control-plane ADR](../../agent_docs/adr/0004-harness-agnostic-operational-control-plane.md)
- [Requirements reset](../agent-dashboard/thoughts.md#requirements-reset--control-plane-not-harness-2026-07-22-to-2026-08-03)
- [Audit handoff](../agent-dashboard/sessions/004_control-plane-audit-ready.md)
- [Existing architecture](../../agent_docs/architecture.md) is useful for substrate orientation
  only; its workspace-memory and classifier sections are superseded by this epic.

The builder must not treat the old workspace-memory requirements, ADR 0001, ADR 0003, or the old
provider/classifier sections of the agent-dashboard epic as active requirements.

## Goal

Make Depot a small operational cockpit for one human managing many repositories, Git worktrees,
files, Git state, dev applications, and persistent native-provider sessions from desktop and
phone. A worktree may contain many concurrent sessions and writers. Depot exposes that concurrency
and does not impose workflow semantics or pretend to prevent file-level conflicts.

## Resolved decisions

- **Boundary:** Depot does not install, translate, synchronize, inspect, validate, repair, or
  invoke harness files, skills, hooks, commands, subagents, or workflows.
- **Live truth:** Git worktrees and tagged tmux sessions are authoritative for filesystem and live
  process state. SQLite is a small operational registry for metadata Git and tmux cannot recover.
- **Primary object:** the UI and new domain code use `Session`, not provider-specific `Chat`.
  Provider and launcher are metadata/details. The existing `chats` SQL table is retained only as a
  compatibility implementation detail during migration; its old semantic columns are dead.
- **Session interaction:** V1 attaches a touch-usable terminal to the native provider process in
  tmux. There is no provider-neutral transcript, chat renderer, pane-output database, or automatic
  prompt seeding.
- **Launch presets:** a launcher has a name, an opaque process command, an optional provider label,
  and a kind (`agent` or `terminal`). Depot never resolves `launch: auto` or probes provider
  executables. V1 launch requests do not carry an initial prompt; the user types after attachment.
- **Workspace files:** `.workspace/` is optional, untracked, harness-owned ordinary Markdown.
  Depot can list/render files when present and must silently tolerate absence, unfamiliar names,
  unfamiliar headings, and arbitrary Markdown. It has no workspace-memory write path.
- **Worktree creation:** creation performs Git worktree setup only. Depot does not initialize
  `.workspace/` and does not automatically run project setup or harness-travel scripts. A future
  explicit project-setup feature is outside this V1.
- **Dev applications:** configured `dev_cmd`, deterministic `DEPOT_PORT`, tmux persistence, and
  server-side `single_instance` remain V1. Dev applications are operational sessions, not agent
  sessions and are never semantically classified.
- **Worktree removal:** explicit guarded trash remains V1 as a Git operation. It requires user
  confirmation, reports dirty state, refuses uncertain ownership or live dev sessions, kills only
  matching Depot sessions, and never snapshots or retires `.workspace/` identity. Reversible
  archive/unarchive is deferred.
- **Deferred features:** provider-specific classifier states, ntfy notifications, PR operations,
  archive/restore/fork, workflow buttons, skill discovery, completion protocols, and any
  provider/harness adapter.
- **Remote security:** ADR 0002 remains in force. Phone access is private, owner-authenticated,
  and terminal-capable; notifications are not a prerequisite for phone use.

## Domain model

The replacement model is intentionally small:

- `Project` — machine-local registry entry for a repository, worktree root, optional `dev_cmd`,
  and `single_instance`.
- `Worktree` — a Git-discovered checkout with name, path, branch, dirty/ahead/behind status, and
  missing state when a previously visible session has lost its checkout.
- `Session` — a persistent tmux-backed process attached to a worktree when known. Fields are
  stable ID, project, worktree name, tmux session, launcher key, optional provider metadata, kind,
  created time, closed time, and last-seen time. It has no objective, checkpoint, workspace ID,
  transcript, or semantic state history.
- `LaunchPreset` — named opaque command recipe plus optional provider label and session kind.
- `DevApp` — a tagged tmux session derived from `dev_cmd`, `DEPOT_PORT`, and
  `single_instance`; its live state is read from tmux.

The minimum durable session record is:

```text
id, project, worktree, tmux_session, launcher, provider, kind,
created_at, closed_at, last_seen_at
```

The migration may keep legacy `workspace_id`, `trashed_at`, and old SQL table names temporarily
for safe forward compatibility, but no new code may read or write those fields. Do not add
`workspaces`, `transitions`, `notified`, `pending_seeds`, or `archived_workspaces` to the new
behavior.

## Canonical operational surface

The first cutover uses the canonical session/worktree routes below. The resource meaning is Git
worktree rather than semantic workspace:

- `GET /api/health` — daemon/environment health.
- `GET /api/tree` — projects, Git worktrees, sessions, dev applications, launchers, and unassigned
  tagged sessions. It must not expose memory readiness, workspace IDs, objectives, setup status,
  archive flags, provider executable resolution, or classifier states.
- `POST /api/sessions` — start one opaque launcher in a selected worktree; body contains project,
  worktree, and launcher only.
- `POST /api/sessions/{id}/close` — guarded kill and close metadata.
- `POST /api/worktrees` — Git worktree creation from project, branch, and optional base only.
- `POST /api/worktrees/{project}/{worktree}/trash` — confirmed guarded Git removal.
- `GET /api/worktrees/{project}/{worktree}/diff` — read-only working-tree diff.
- `GET /api/worktrees/{project}/{worktree}/file?path=...` — confined Markdown/plaintext view.
- `POST /api/dev-apps/{project}/{worktree}/start` and `/stop` — tagged tmux dev sessions.
- `/ws/events` — lossy tree-change events.
- `/ws/term/{target}` — guarded terminal attachment and user keystrokes.

The old memory, checkpoint, archive, PR, setup-stream, and classifier endpoints are removed from
the V1 surface. No compatibility alias is required for the old semantic `/api/workspaces/...`
routes; the frontend and tests migrate to the canonical routes above.

## Tasks

| # | Sub-spec | Depends on | Hotspots | Status |
|---|---|---|---|---|
| 01 | [Session state and tree contract](./01-session-state-and-tree.md) | — | migrations | ready |
| 02 | [Opaque launchers and tmux sessions](./02-opaque-launchers-and-tmux.md) | 01 | process-lifecycle, keystroke-injection | ready |
| 03 | [Worktrees, files, diffs, and dev apps](./03-worktrees-files-and-dev-apps.md) | 01, 02 | destructive-lifecycle, path-traversal | ready |
| 04 | [Control-room web cutover](./04-control-room-web-cutover.md) | 01–03 | frontend-state, terminal-I/O | ready |
| 05 | [Remove semantic and provider workflow subsystems](./05-remove-semantic-subsystems.md) | 01–04 | migrations, deletion | ready |
| 06 | [Security, phone cutover, and documentation](./06-hardening-and-cutover.md) | 01–05 | auth, exposure, process-lifecycle | ready |

Each task is independently reviewable and must leave `make check` green. Do not run tasks in
parallel: the frontend and deletion tasks depend on the replacement backend contracts.

## Explicitly out of scope

- Any `.workspace/` initialization, mutation, checkpoint, history, repair, schema validation, or
  identity registry.
- Provider executable discovery, provider adapters, harness installation, harness synchronization,
  harness inspection, workflow invocation, and automatic `send_keys` seeding.
- Provider-neutral transcript storage or semantic chat rendering.
- Classifier-derived `needs-input`, `done`, or provider prompt states; ntfy push.
- PR create/status, reversible archive, restore, fork, snapshot, promotion, parent/child worktrees,
  workflow buttons, skill registries, and completion protocols.
- Automatic project setup, `setup_cmd`, `archive_cmd`, and the `DEPOT_ROOT_PATH` /
  `DEPOT_WORKSPACE_NAME` harness-travel contract.
- Textual UI restoration or broad unrelated frontend redesign.

## Epic acceptance

- A fresh worktree can be created and viewed without `.workspace/` files, objectives, setup runs, or
  identity registration.
- Two or more native-provider sessions can run in one worktree, remain independently attachable
  after a daemon restart, and appear together in the tree.
- Depot never sends an automatic prompt or readiness seed; all provider interaction after launch is
  terminal input from the user.
- A configured launcher is treated as an opaque command; an unavailable provider executable is not
  diagnosed by Depot and no provider adapter is consulted.
- Optional arbitrary Markdown under `.workspace/` can be viewed when explicitly requested; absent
  or unfamiliar files never make a worktree unavailable.
- Git diff, confined file reads, dev-app start/stop, and phone terminal attachment work without
  semantic workspace identity.
- Trash cannot remove a worktree without explicit confirmation and safe session/dev guards, and it
  never snapshots, writes, or validates `.workspace/`.
- No V1 tree/API/UI path exposes semantic workspace memory, classifier state, provider executable
  resolution, PR state, archive flags, or setup-run state.
- `make check` passes, and the final task records a real desktop plus phone walkthrough.

## Verification and handoff rule

Every sub-spec uses the repository quality gate (`make check`) and targeted tests named in that
sub-spec. The final task must exercise the actual daemon, tmux sessions, Git worktrees, file/diff
views, dev app, and phone terminal path. A builder must stop and report if implementation reveals a
new product decision; it must not revive an old workspace-memory or provider-adapter requirement
to fill a gap.
