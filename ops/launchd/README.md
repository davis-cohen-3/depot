# Depot daemon LaunchAgent

Prod daemon: `DEPOT_ENV=prod`, port 33768, tmux socket `depot` (see the
[epic README](../../specs/agent-dashboard/README.md) env table).

Install (one-time):

```sh
mkdir -p ~/.local/state/depot   # launchd won't create the log dir
cp ops/launchd/com.depot.daemon.plist ~/Library/LaunchAgents/
launchctl bootstrap gui/$(id -u) ~/Library/LaunchAgents/com.depot.daemon.plist
```

Redeploy after a pull: `make deploy` (ff-only pull, `uv sync`, `launchctl kickstart -k`).

Remove: `launchctl bootout gui/$(id -u)/com.depot.daemon`.

## Phone access over the tailnet (task 10)

`make serve-setup` (→ `scripts/serve-setup.sh`) points `tailscale serve` at the prod daemon
(`https://<host>.ts.net/` → `127.0.0.1:33768`, **tailnet only** — funnel is forbidden and the
script asserts it is off), then injects `DEPOT_TS_HOST=<host>.ts.net` into the **installed** copy
of this plist and restarts the daemon, so the Origin/Host guard trusts the tailnet host. The
machine-specific hostname therefore lives only in `~/Library/LaunchAgents/…`, never in git.

Read-only preflight (exposes nothing): `./scripts/serve-setup.sh --check`.
