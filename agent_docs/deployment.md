# Deployment

How Depot runs on this machine: a persistent macOS LaunchAgent daemon (prod) plus an isolated
foreground dev daemon, with private Tailscale Serve for phone access.

## Environments

|                | prod                                   | dev                                  |
|----------------|----------------------------------------|--------------------------------------|
| Start          | LaunchAgent `com.depot.daemon`         | `make daemon-dev` (foreground, `--reload`) |
| `DEPOT_ENV`    | `prod` (default)                       | `dev`                                |
| HTTP port      | 33768                                  | 33769                                |
| tmux socket    | `depot`                                | `depot-dev`                          |
| State dir      | `~/.local/state/depot`                 | `~/.local/state/depot-dev`           |

Both daemons bind `127.0.0.1` only; remote access goes through Tailscale Serve (below). Chats
and dev servers live in the environment's own tmux server, so prod and dev never see each
other's sessions.

Environment overrides (resolved in `src/depot/daemon/env.py`): `DEPOT_ENV`,
`DEPOT_STATE_DIR`, `DEPOT_CONFIG_PATH` (default `~/.config/depot/projects.yaml`),
`DEPOT_TS_HOST` (tailnet hostname the Origin/Host guard trusts), and
`DEPOT_NTFY_TOPIC` / `DEPOT_NTFY_SERVER` (push notifications).

## Install / update the service — `make install`

`make install` runs, in order: `make setup` (uv + npm deps), the web build,
`uv run depot install --project-root <repo>`, `./scripts/serve-setup.sh`, and
`uv run depot doctor`.

`depot install` (`src/depot/install.py`) renders
`~/Library/LaunchAgents/com.depot.daemon.plist` from the current checkout: it runs
`uv run --project <repo> python -m depot.daemon` with `DEPOT_ENV=prod` and the resolved
`PATH`/config path; `RunAtLoad` + `KeepAlive` keep the daemon up. The plist is written
atomically, and an existing `DEPOT_TS_HOST` is carried over from the installed copy so
reinstalling never drops tailnet access. Re-running is safe and is how the service definition
updates:

- plist unchanged → `launchctl kickstart -k` (restart in place)
- plist changed → `launchctl bootout` + `bootstrap` (launchd drops stale cached paths)
- not loaded → `bootstrap`

## Redeploy after a pull — `make deploy`

`git pull --ff-only` + `uv sync` + `launchctl kickstart -k gui/$(id -u)/com.depot.daemon`.
Use it when only Python code changed; re-run `make install` when the plist inputs (repo path,
uv, config path) or the web bundle changed.

## Phone access — Tailscale Serve, Funnel forbidden

`./scripts/serve-setup.sh` (run by `make install`; also `make serve-setup`) points
`tailscale serve` at the prod daemon — `https://<host>.ts.net/` → `127.0.0.1:33768`,
**tailnet only**. Tailscale **Funnel (public-internet exposure) is forbidden**: the terminal
WebSocket types into bypass-permissions agents, so the script asserts Funnel is off and fails
closed when it cannot prove it. It then injects `DEPOT_TS_HOST=<host>.ts.net` into the
**installed** plist copy and restarts the daemon so the Origin/Host guard trusts the tailnet
host — the machine-specific hostname lives only under `~/Library/LaunchAgents/`, never in git.

Read-only preflight (exposes nothing, mutates nothing): `./scripts/serve-setup.sh --check`.

## Runtime state and logs

Everything machine-local lives under the environment's state dir
(`~/.local/state/depot[-dev]/`):

- `depot.db` — operational SQLite (chats, workspace registry, setup runs; see
  [data-model.md](data-model.md))
- `daemon.log` / `daemon.err.log` — LaunchAgent stdout/stderr (prod; the dev daemon logs to
  its foreground terminal)
- `logs/<session>.log` — piped tmux pane output per chat session
- `setup/<workspace_id>/<run_id>.log` — worktree setup runs
- `workspace-locks/` — per-workspace fcntl locks for checkpoint writes

## Inspect / restart / uninstall

- **Inspect:** `uv run depot doctor` (config, providers, Tailscale, daemon reachability,
  workspace identity); `launchctl print gui/$(id -u)/com.depot.daemon`;
  `curl http://127.0.0.1:33768/api/health`.
- **Restart:** `launchctl kickstart -k gui/$(id -u)/com.depot.daemon`.
- **Uninstall:** `launchctl bootout gui/$(id -u)/com.depot.daemon`, then delete
  `~/Library/LaunchAgents/com.depot.daemon.plist`. State under `~/.local/state/depot/`
  survives until removed by hand.
