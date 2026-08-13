# Depot

Depot is a local-first operational cockpit for repositories, Git worktrees, files, Git state,
dev applications, and persistent native-provider sessions. It is harness-agnostic: configured
launchers are opaque commands run in tmux, and the user interacts with the native process through
the terminal.

## Setup

Copy the machine-local registry and edit its paths:

```sh
cp config/projects.example.yaml ~/.config/depot/projects.yaml
make install
```

`make install` installs dependencies, builds the web shell, installs the macOS daemon, configures
private Tailscale Serve, and runs `depot doctor`. Development runs with `make daemon-dev` on port
33769 and socket `depot-dev`; production uses port 33768 and socket `depot`.

## Registry

`~/.config/depot/projects.yaml` contains:

- `projects`: repository path, worktree root, optional `dev_cmd`, and `single_instance`;
- `launchers`: a name, opaque `launch` command, optional provider label, and `agent` or `terminal`
  kind.

Depot never probes provider executables, substitutes a prompt, initializes `.workspace/`, runs
setup/archive hooks, or invokes harness files. A launcher starts only after an explicit user
action; the first instruction is typed into the attached terminal.

Git worktrees and tagged tmux sessions are live truth. SQLite stores only session metadata needed
for stable identity and reconciliation. Multiple sessions and concurrent writers in one worktree
are supported.

## Phone access

`make install` uses private tailnet-only Tailscale Serve through a dedicated owner-authenticated
loopback gateway. Public Funnel is forbidden and the setup script fails closed unless it proves
Funnel is off. Open the URL reported by `depot doctor` from a device on the same tailnet.
