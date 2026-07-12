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

`DEPOT_TS_HOST` (the tailnet hostname allowed by the Origin/Host guard) joins
`EnvironmentVariables` when task 10 wires up `tailscale serve` — not needed until then.
