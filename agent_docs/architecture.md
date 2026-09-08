# Architecture

Depot is a local-first operational cockpit. Git worktrees and tagged tmux sessions are live truth;
the daemon keeps only metadata that those systems cannot reconstruct cleanly.

```text
Browser PWA ── HTTP + WebSocket ── FastAPI daemon ── git / tmux
       │                              │
       └── private Tailscale Serve ───┘

git worktrees: repository/files/Git state
tmux socket: native sessions and dev applications
SQLite: stable session metadata only
```

## Runtime boundary

The daemon treats every provider and harness as opaque. A `LaunchPreset` supplies a command,
optional provider label, and kind. An explicit user action starts that command in the selected Git
worktree with a tagged tmux session. Depot does not resolve executables, inspect process output,
seed prompts, write transcripts, invoke hooks/skills/workflows, or own `.workspace/` files.

`Session` is the primary UI/domain object. Multiple sessions may attach to one worktree. A daemon
restart reconciles stable session rows with `@depot_session_id` and `@depot_kind`; unknown tagged
sessions are adopted as unassigned and are never killed merely for being unknown. `@depot_chat_id`
is read only as a migration fallback for existing local state.

Dev applications are separate tagged tmux sessions named `dev-<project>--<worktree>`. They receive
`DEPOT_ENV`, `DEPOT_PROJECT`, `DEPOT_WORKTREE`, and deterministic `DEPOT_PORT`; their state is
generic live/exited/missing and is never classified semantically.

## Canonical surface

The daemon exposes `/api/health`, `/api/tree`, session launch/close, Git worktree create/trash,
confined file and diff reads, dev-app start/stop, `/ws/events`, and `/ws/term/{target}`. The web
shell never launches on load, tree refresh, pane restore, or service-worker update. The shell's
phone layout is list → pane: one full-screen pane at a time, reached from the card list and
returned to with Back; it consumes exactly the same routes as the desktop.

## Persistence

Fresh state creates only the operational `chats` SQLite substrate. Its legacy physical column names
are mapped at the store boundary to `Session` fields:

```text
id, project, worktree, tmux_session, launcher, provider, kind,
created_at, closed_at, last_seen_at
```

An existing database with retired tables/columns is opened additively and left readable for safe
forward migration. New code does not read or write workspace registries, setup runs, transitions,
notification deduplication, pending seeds, archive flags, or tombstones.

## Security and lifecycle

The daemon binds locally; Tailscale Serve is the private remote gateway and Funnel is forbidden.
`OriginHostGuard` requires the exact allowed Host and Origin for unsafe HTTP and all WebSocket
upgrades, rejects duplicates, and fails closed. Terminal viewers attach only to Depot-owned tags,
keystrokes are passed as WebSocket bytes, file reads are confined beneath the selected worktree,
and trash requires confirmation plus dirty/dev/ownership guards before `git worktree remove --force`.

`.workspace/` is optional untracked Markdown. Depot neither initializes, validates, repairs,
checkpoints, synchronizes, nor requires it.
