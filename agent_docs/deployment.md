# Deployment

Depot runs as a persistent macOS LaunchAgent in production and as an isolated foreground daemon
for development. Both bind loopback; phone traffic goes through private Tailscale Serve.

| | prod | dev |
|---|---|---|
| Start | LaunchAgent `com.depot.daemon` | `make daemon-dev` |
| `DEPOT_ENV` | `prod` | `dev` |
| HTTP port | 33768 | 33769 |
| Remote gateway | 127.0.0.1:33767 (prod only) | none |
| tmux socket | `depot` | `depot-dev` |
| state dir | `~/.local/state/depot` | `~/.local/state/depot-dev` |

`make install` installs dependencies, builds the web shell, writes the LaunchAgent plist,
configures tailnet-only Serve, and runs `depot doctor`. `make deploy` updates dependencies and
kickstarts the installed daemon; rerun `make install` when the frontend bundle or plist inputs
change.

## Phone access

`scripts/serve-setup.sh` maps the tailnet HTTPS endpoint to the dedicated owner-authenticated
gateway at `127.0.0.1:33767`, proves Funnel is off, derives the local Tailscale owner login, and
configures `DEPOT_TS_HOST` plus `DEPOT_TS_OWNER_LOGIN` in the installed plist. The ordinary
desktop daemon remains on `127.0.0.1:33768`; `OriginHostGuard` trusts only the configured exact
Host/Origin values, and the gateway rejects every request without the exact Tailscale identity.
Use `./scripts/serve-setup.sh --check` for a read-only preflight.

## Runtime state

The state directory contains:

- `depot.db` — the minimal operational session registry;
- `daemon.log` and `daemon.err.log` — LaunchAgent output;
- no transcript sink: Depot does not run `tmux pipe-pane` or persist pane output.

Git worktrees and tagged tmux sessions remain authoritative. A daemon restart reconciles existing
sessions and does not launch replacements. `depot doctor` reports config, launcher count,
Tailscale, and daemon health.
