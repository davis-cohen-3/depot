<!-- Sub-spec of ./README.md. One build run; depends on 01. -->
---
status: ready
tier: T3
hotspots: [process-lifecycle, keystroke-injection]
---

# 02 · Launch opaque presets and attach native tmux sessions

> Part of the [Depot control-plane V1](./README.md) epic. **Depends on [01](./01-session-state-and-tree.md)**
> for the `Session` record and tree contract.

## Goal

Make session launch provider-neutral. Depot starts exactly the configured process recipe in the
selected worktree, records operational metadata, and exposes a persistent tmux terminal. It does
not resolve providers, inspect output, seed prompts, or interpret a harness.

## Approach

1. Replace `Profile` behavior with `LaunchPreset`: name, required opaque `launch` command, optional
   provider label, and kind (`agent` or `terminal`). Keep YAML lookup local and explicit.
2. Remove `launch: auto`, executable probing, provider adapters, `agent` classifier gating,
   `orient_via`, `seed_via`, orientation seeds, pending seeds, and automatic `send_keys` calls.
   The user types any initial instruction through the attached terminal.
3. Do not accept a `prompt` field in the V1 launch request. A launcher command is not a provider
   protocol; the configured process owns its arguments and startup behavior.
4. Launch a new tmux session with `@depot_session_id=<Session.id>` and
   `@depot_kind=agent|terminal`. Keep `@depot_dev` for dev applications. Read old
   `@depot_chat_id` tags during migration, but new sessions use the new tag and the `Session.id`
   row.
5. Inject only operational identity needed by Depot (`DEPOT_ENV`, project, worktree, and session
   ID). Remove `DEPOT_ROOT_PATH` and `DEPOT_WORKSPACE_NAME`; they are the old harness-travel
   contract. Do not invoke project setup or archive commands from launch.
6. Preserve the existing terminal bridge, viewer-session isolation, literal user keystrokes, target
   ownership checks, and guarded close behavior. A daemon restart must reattach to a live session;
   it must never start a replacement process.

## Task decomposition

1. Implement `LaunchPreset` loading and remove provider-resolution dependencies — depends on 01.
2. Simplify launch command construction and session creation/tagging — depends on #1.
3. Update reconciliation, close, terminal target validation, and session response handling — depends
   on #2.
4. Update launch/tmux/reconcile/terminal tests, including a no-seeding regression — depends on #3.

## Acceptance criteria

- [ ] A configured arbitrary command launches in a selected worktree without provider executable
      lookup or provider adapter resolution.
- [ ] Two launchers can start concurrently in one worktree and each has a distinct stable session
      ID, tmux session, terminal target, launcher, provider label, and kind.
- [ ] Launching never reads `.workspace/`, checks memory readiness, constructs an orientation seed,
      or calls `send_keys` automatically.
- [ ] The browser terminal can type into a live native process; input is literal and no workflow
      or provider-specific command is synthesized.
- [ ] A daemon restart preserves and reattaches to a live tmux process without launching another
      process.
- [ ] Closing a session kills only the tmux target whose Depot tag matches the session record.
- [ ] The old provider registry and classifier/seed fields have no runtime imports or tree output.
- [ ] Targeted launch, tmux, reconcile, and terminal WebSocket tests pass, followed by `make check`.

## Out of scope

- Dev-app creation and `DEPOT_PORT` (task 03).
- Phone layout and frontend launcher controls (task 04).
- Notifications, classifier states, PR operations, and workflow buttons (tasks 05–06).

## Risk hotspots touched

- **keystroke-injection:** preserve literal terminal input and eliminate automatic seed paths.
- **process-lifecycle:** never duplicate or kill a session solely because a row is stale.

## Context pointers

- `src/depot/config.py` — current profile schema to simplify.
- `src/depot/providers.py` — provider registry to remove from the runtime path.
- `src/depot/daemon/launch.py` — current provider/orientation/seed behavior.
- `src/depot/daemon/tmux.py` — session creation, tags, viewer sessions, and guarded kills.
- `src/depot/daemon/bridge.py` — terminal I/O seam to preserve.
- `tests/test_daemon_launch.py`, `tests/test_daemon_tmux.py`, `tests/test_daemon_term_ws.py` —
  targeted regression seams.

## Verification

Use stub commands that visibly record their argv/cwd/env, launch two sessions in one fixture
worktree, restart the daemon against the same tmux socket, and exercise a real terminal round trip.
Confirm the command log contains no provider lookup, orientation seed, or automatic keystroke.
Finish with `make check`.
