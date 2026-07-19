# Depot

A local-first web workspace for managing Git worktrees, native coding-agent terminals, dev
servers, and project context. Depot keeps Claude, Codex, and future agent CLIs native inside tmux;
opening Depot never starts an agent process.

## Setup

1. Create the machine-local project registry, then edit its repository paths:

   ```sh
   cp config/projects.example.yaml ~/.config/depot/projects.yaml
   ```

2. Install dependencies, build the web UI, install/start the persistent macOS daemon, configure
   private Tailscale Serve, and run diagnostics:

   ```sh
   make install
   ```

Run `uv run depot doctor` at any time to inspect configuration, provider resolution, Tailscale,
and daemon health. Development remains isolated at `make daemon-dev` (port 33769, tmux socket
`depot-dev`); the installed service uses port 33768 and tmux socket `depot`.

Provider profiles may use `launch: auto` when Depot has a built-in adapter. Explicit commands are
preserved for custom CLIs and local-model coding harnesses. A model server by itself is not an
agent process; configure a coding-agent CLI that targets that endpoint.

## Registry

`~/.config/depot/projects.yaml` lists every project Depot knows about — repo path, worktree
root, and the setup/dev/archive commands to run. See `config/projects.example.yaml`.

`projects/<name>/{setup,run,archive}.sh` hold the actual scripts (ported from each project's old
`conductor/` folder). Depot always invokes them with `cwd` set to the worktree, and exports
`DEPOT_ROOT_PATH` (the canonical checkout) and `DEPOT_WORKSPACE_NAME` (the worktree name).
Run and archive scripts also get `DEPOT_PORT` — a per-worktree port derived deterministically
from the project and worktree names (43000–43999), so concurrent worktrees don't collide and
archive scripts can scope cleanup to the same port a past run used. Scripts with externally
pinned ports (e.g. OAuth redirect allowlists) are free to ignore it.

`single_instance: true` means only one dev server can run for that project at a time (e.g.
smoke-screen, whose web/admin ports are pinned for OAuth) — starting one elsewhere prompts to
stop the running one first. `single_instance: false` (e.g. melting-v1, melting-v2) allows concurrent dev
servers across worktrees.

## Phone access

`make install` uses Tailscale Serve for private tailnet-only HTTPS. Public Tailscale Funnel is
forbidden and the setup script fails closed unless it can prove Funnel is off. Install Tailscale
on the phone, join the same tailnet, then open the URL printed by `depot doctor`.
