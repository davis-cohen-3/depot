# Architecture

Depot is a local-first cockpit for git worktrees, agent chats, and dev servers. One
long-running daemon owns orchestration and state; agents run natively inside tmux; a PWA
renders it all. Opening Depot never starts an agent process.

## Layers

```
Browser (web/ PWA, xterm.js)          phone via Tailscale Serve (tailnet-only)
        │  HTTP + WebSocket (127.0.0.1:33768 prod / :33769 dev)
Daemon  (src/depot/daemon/ — FastAPI/uvicorn, launchd-supervised in prod)
        │  subprocess: tmux -L <socket> / git / gh / setup scripts
tmux server (socket `depot` prod / `depot-dev` dev)
        └─ sessions: chat-<id8> (agent CLIs) · dev-<project>--<ws> · plain shells
```

Beside the daemon, `depot` (src/depot/cli.py) is a short-lived CLI process — doctor /
install / project add / workspace memory ops — sharing the same service modules and state
files. The web UI is static files served by the daemon; there is no other server.

## Process boundaries

- **Daemon ↔ agents:** agents are ordinary processes inside tmux sessions. The daemon
  launches them (profile `launch` templates), observes them (pane state + captured output),
  and types into them (guarded `send-keys`) — it never owns them as child processes, so a
  daemon restart loses nothing: boot **reconciliation** re-matches SQLite chat rows to live
  sessions by the `@depot_chat_id` tmux tag, closing dead rows and adopting unknown live
  sessions.
- **Prod ↔ dev:** separate ports, tmux sockets, and state dirs (see
  [deployment.md](deployment.md)); the two never see each other's sessions.
- **Terminal path:** the browser's xterm attaches over `/ws/term/{target}`; the daemon spawns
  a private tmux *viewer session* grouped onto the target and bridges its pty to the
  WebSocket (`bridge.py`, bounded queue backpressure). Only sessions tagged `@depot_chat_id`
  or `@depot_dev` are viewable.

## Data flow

- UI actions → REST (`/api/…`); the full tree (projects → workspaces → chats, plus profile
  availability) is one `GET /api/tree` recomputed live from the registry + git + tmux + SQLite.
- Live updates ← `/ws/events` (lossy per-subscriber queues): `tree_changed` plus streamed
  setup/dev-server output lines; clients refetch the tree on change.
- A background **monitor** ticks ~1.5s per agent chat: pane state + ANSI-stripped output tail
  → `classify.py` (running / idle / needs-input / done / crashed) → state transitions in
  SQLite → ntfy push on needs-input/done (metadata-only), and delivers queued `send_keys`
  seeds once the session is ready.
- Worktree lifecycle: create (git worktree add + async setup run, output streamed), archive /
  unarchive (state-only flag), trash (archive_cmd → guarded chat kills → `git worktree
  remove --force`), PR create/status via `gh`.

## Persistence boundaries (details in [data-model.md](data-model.md))

- **Machine-local operational state:** `~/.local/state/depot[-dev]/` — SQLite `depot.db`
  (chats, transitions, workspace registry, setup runs) + logs. Disposable in principle;
  reconciliation and re-derivation (e.g. `ports.py`) are designed around that.
- **Portable workspace memory:** `.workspace/` inside each worktree — travels with the
  checkout, never committed (ignored via `.git/info/exclude`).
- **Machine-local config:** `~/.config/depot/projects.yaml` (see
  [configuration.md](configuration.md)).
- Code truth stays in git worktrees themselves; Depot stores no copy of it.

## Security boundary

Threat model: the terminal WebSocket types keystrokes into bypass-permissions agents, so the
network surface is kept private and the keystroke path narrow. (Auth model: ADR 0002.)

- Daemon binds `127.0.0.1` only. Remote access is Tailscale Serve, **tailnet-only — Funnel
  is forbidden** and `scripts/serve-setup.sh` fails closed unless it proves Funnel off.
- `OriginHostGuard` middleware allowlists Host and Origin (localhost + `DEPOT_TS_HOST`),
  rejects duplicate headers, and requires Origin on unsafe methods and WS upgrades.
- Keystroke injection guards: `send-keys -l --` (literal, never key names); queued seeds
  sanitized (`sanitize_seed` collapses CR/LF/ESC/Ctrl); `{prompt}` templates must be unquoted
  (rejected at config load).
- Guarded kills: only tmux sessions whose `@depot_chat_id` / `@depot_dev` tag matches the
  record being closed are destroyed; trash re-checks `dev_session_live` right before the
  forced worktree removal (TOCTOU) and kills before tombstoning.
- Read paths are confined: artifact/file reads resolve inside the worktree root
  (`confine.py` — absolute/`..`/symlink escapes rejected); setup-log reads are pinned under
  the state dir.
- Push notifications are metadata-only by construction — pane output never reaches the
  builder (`notify.py`).

## Key invariants

- `DEPOT_PORT` is re-derivable without stored state (`ports.py` hash-seeded) — cleanup can
  agree with a start it never saw.
- The `DEPOT_*` env contract reaches every `setup_cmd`/`dev_cmd`/`archive_cmd`; the scripts
  in `projects/` depend on it unconditionally.
- `single_instance` is enforced server-side in the daemon (per-project start lock), and
  per-(project, workspace) mutexes serialize create/archive/trash/launch.
- **Archive ≠ trash:** archive is a reversible flag (no script, nothing removed); trash runs
  `archive_cmd` then force-removes the worktree — the only destructive path.
