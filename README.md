# Depot

A terminal dashboard for managing git worktrees, dev servers, and PRs across all projects —
replaces conductor.build. Built with [Textual](https://textual.textualize.io/).

## Setup

```sh
uv sync
cp config/projects.example.yaml ~/.config/depot/projects.yaml   # then edit paths for your machine
uv run depot
```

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

## Keybindings

| Key | Action |
|-----|--------|
| `n` | New worktree (prompts for branch, runs `git worktree add` + setup) |
| `o` | Open shell at the selected worktree (suspends the TUI, resumes on exit) |
| `r` | Start the dev server for the selected worktree |
| `l` | View live logs for a running dev server |
| `p` | `gh pr create` for the selected worktree |
| `x` | Archive/remove the selected worktree |
| `R` | Refresh |
| `q` | Quit |

## Status

v1: worktree/dev-server/PR management across smoke-screen, melting-v1, melting-v2, and harness. Planned next:
agent launcher (`o` → launch Claude Code/Codex/Hermes instead of a bare shell), harness
viewer/editor, eventual Life OS hub integration.
