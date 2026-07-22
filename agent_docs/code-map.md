# Code map — module ownership

What each module owns. Shape and flows: [architecture.md](architecture.md).

## `src/depot/` — CLI + shared services

| Module | Owns |
|---|---|
| `__init__.py` | Console-script entry — delegates everything to `cli.run`. |
| `cli.py` | Argparse surface: `doctor`, `install`, `project add`, `workspace …` (JSON in/out). |
| `config.py` | Registry parsing → frozen `Project` / `Profile`; `{prompt}`-quoting rejection. |
| `project_registry.py` | `project add` (local / GitHub clone): validation, flock + atomic YAML write. |
| `providers.py` | Provider adapters: resolve `launch: auto` to a real executable (claude, codex). |
| `worktrees.py` | Git worktree discover / branch-validate / add / create (setup) / archive-hook / remove. |
| `ports.py` | Deterministic `DEPOT_PORT` per (project, worktree), 43000–43999, stateless. |
| `pr_status.py` | `gh` PR create + status. |
| `doctor.py` | `DoctorReport`: providers, Tailscale, daemon reachability, workspace identity. |
| `install.py` | LaunchAgent plist render + bootstrap/kickstart lifecycle (see [deployment.md](deployment.md)). |

## `src/depot/daemon/` — the FastAPI daemon

| Module | Owns |
|---|---|
| `__main__.py` | `python -m depot.daemon` → uvicorn. |
| `env.py` | `DaemonEnv`: DEPOT_ENV/ports/sockets/state-dir/config/ts-host/ntfy resolution. |
| `app.py` | All HTTP/WS routes; lifespan (reconcile, monitor); per-workspace mutexes; SPA serving. |
| `middleware.py` | `OriginHostGuard` — Host/Origin allowlist, WS included. |
| `store.py` | SQLite (`depot.db`) schema + CRUD: chats, transitions, notified, pending_seeds, archived_workspaces, workspaces, setup_runs. |
| `tmux.py` | Every tmux subprocess call: sessions, tags, send-keys `-l --`, capture, pipe-pane. |
| `launch.py` | Chat launch: template render, seed sanitization, orientation seed, tag + record. |
| `classify.py` | Pure state machine: pane + output tail → running/idle/needs-input/done/crashed. |
| `monitor.py` | Background tick: classify → transitions → seed delivery → ntfy. |
| `notify.py` | ntfy push, metadata-only builder. |
| `reconcile.py` | Boot: SQLite manifest ↔ live tmux sessions by `@depot_chat_id`; adoption; pruning. |
| `bridge.py` | pty ↔ WebSocket bridge with bounded-queue backpressure. |
| `dev_servers.py` | Dev-server sessions (`dev-<project>--<ws>`), `@depot_dev` tag, port queries. |
| `events.py` | In-process event bus behind `/ws/events` (lossy queues). |
| `diff.py` | `git diff HEAD` + untracked → structured hunks for the diff pane. |
| `artifacts.py` | Confined worktree file reads (markdown/plaintext allowlist, 2 MB cap). |
| `confine.py` | `resolve_within` path-escape guard. |

## `src/depot/workspace/` — portable workspace memory

| Module | Owns |
|---|---|
| `service.py` | The operations: initialize, orient, validate, register, checkpoint, history. |
| `models.py` | Value objects (`WorkspaceMap`, `Orientation`, `ValidationReport`, history types). |
| `codec.py` | Parse/render `workspace.md` + history records; embedded Markdown templates. |
| `paths.py` | Worktree-root discovery; `.workspace/` layout; `info/exclude` self-ignoring. |
| `validate.py` | Structural validation of the `.workspace/` tree. |
| `identity.py` | Memory-UUID ↔ SQLite-registry alignment states + repair; checkpoint actor check. |
| `transactions.py` | Per-workspace fcntl locks, atomic + exclusive writes. |
| `errors.py` | `WorkspaceError(code, message, path, details)`. |

## `web/src/` — the PWA cockpit

| Area | Owns |
|---|---|
| `App.tsx`, `main.tsx` | Shell, view state (mobile/desktop), routing between tree and workspace. |
| `api.ts` | REST + WebSocket client for the daemon surface. |
| `components/Tree.tsx`, `Dashboard.tsx` | Project → workspace tree with status badges; overview counts. |
| `components/WorkspaceOverview.tsx` | One workspace: memory, validation, git status, setup log. |
| `components/TerminalPane.tsx` | xterm.js over `/ws/term/{target}`. |
| `components/DiffPane.tsx`, `MarkdownPane.tsx` | Diff viewer; memory/artifact rendering. |
| `components/PaneGrid.tsx` + `usePanes` | Multi-pane layout (terminals, diff, markdown side by side). |
| `components/LaunchForm.tsx`, `AddProjectForm.tsx` | Chat launch; project registration. |
| `useEvents`, `deeplink.ts`, `pwa.ts` | `/ws/events` subscription; `#chat:` deeplinks; service-worker updates. |
