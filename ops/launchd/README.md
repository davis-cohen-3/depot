# Depot daemon LaunchAgent

Prod daemon: `DEPOT_ENV=prod`, port 33768, tmux socket `depot` (see the
[epic README](../../specs/agent-dashboard/README.md) env table).

Install or update from the Depot checkout:

```sh
make install
```

Depot generates `~/Library/LaunchAgents/com.depot.daemon.plist` from the current repository,
resolved `uv`, config, HOME, and PATH. Re-running installation is safe: unchanged services are
kickstarted; changed service definitions are booted out and bootstrapped again so launchd does not
retain stale cached paths.

Redeploy after a pull: `make deploy` (ff-only pull, `uv sync`, `launchctl kickstart -k`).

Remove: `launchctl bootout gui/$(id -u)/com.depot.daemon`.

## Phone access over the tailnet (task 10)

`make serve-setup` (also run by `make install`) points `tailscale serve` at the prod daemon
(`https://<host>.ts.net/` → `127.0.0.1:33768`, **tailnet only** — funnel is forbidden and the
script asserts it is off), then injects `DEPOT_TS_HOST=<host>.ts.net` into the **installed** copy
of this plist and restarts the daemon, so the Origin/Host guard trusts the tailnet host. The
machine-specific hostname therefore lives only in `~/Library/LaunchAgents/…`, never in git.

Read-only preflight (exposes nothing): `./scripts/serve-setup.sh --check`.
