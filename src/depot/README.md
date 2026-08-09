# Depot source map

Depot has one operational boundary: the daemon projects configured repositories and Git worktrees,
tagged tmux sessions, read-only files/diffs, and persistent dev applications into the web shell.

- `config.py` — frozen `Project` and opaque `LaunchPreset` values from the machine-local YAML;
- `project_registry.py` — the atomic writer for project registration;
- `worktrees.py` — Git discovery, branch validation, creation with buffered setup_cmd, and guarded removal (archive_cmd must succeed before force-remove);
- `daemon/app.py` — canonical HTTP/WebSocket routes and Origin/Host guard integration;
- `daemon/store.py` — minimal SQLite session registry using the legacy `chats` table as a safe
  migration substrate;
- `daemon/tmux.py` — tagged session creation, reconciliation tags, dev tags, and viewer sessions;
- `daemon/launch.py` / `daemon/reconcile.py` — opaque launch and restart reconciliation;
- `daemon/tree.py` — live Git/tmux/SQLite tree projection;
- `daemon/artifacts.py`, `diff.py`, `confine.py` — read-only confined file and diff views;
- `daemon/dev_servers.py` / `ports.py` — persistent tagged dev apps and deterministic ports;
- `daemon/bridge.py` — terminal WebSocket PTY bridge;
- `web/src/` — responsive tree, worktree control room, terminal, diff, and Markdown panes.

The CLI exposes `doctor`, `install`, and `project add`. It has no workspace-memory or workflow
commands. `.workspace/` remains optional ordinary Markdown owned by whatever harness or repository
places it there; Depot only reads explicitly requested renderable files.
