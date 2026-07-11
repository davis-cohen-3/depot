# Architecture

Today: a single-process Textual TUI, no daemon, no persistence beyond the git worktrees and
`projects.yaml` themselves. Everything is discovered live (git status, running processes) on
each render — there is no cached/stale-state problem to reason about yet.

## Components / where things live
- `config.py` — the project registry: parses `~/.config/depot/projects.yaml` into `Project`
  objects. The only source of truth for what repos/worktree-roots/commands exist.
- `worktrees.py` — read-only discovery (`git status` per worktree) + the two mutating ops,
  `create_worktree` / `remove_worktree`, both of which shell out to git and the project's
  configured scripts.
- `servers.py` — `ServerManager`: tracks running dev servers as asyncio subprocess handles keyed
  by `(project, worktree)`; pumps stdout into a bounded log `deque` for the UI to tail.
- `ports.py` — pure function, no state: derives a stable port for `(project, worktree)` from a
  hash, then checks for a free port starting there. No persistence — rederived every call.
- `pr_status.py` — one-shot `gh pr view` lookup, called off the event loop.
- `app.py` + `screens/` — the Textual presentation layer. Owns no logic itself; it calls into
  the four modules above and renders their results. **FROZEN** (see `CLAUDE.md`).

## Boundaries & data flow
`projects.yaml` → `config.load_projects()` → `Project[]` held by `DepotApp` → `DashboardScreen`
calls `worktrees.discover(project)` per project to build the tree, and
`ServerManager.handle_for()` to overlay live dev-server state on each row. User actions
(`n`/`r`/`l`/`p`/`x`) call directly into `worktrees.*` / `ServerManager.*` / `pr_status.*` —
there is no intermediate service layer; the screen IS the controller.

Every mutating shell-out (`setup_cmd`, `dev_cmd`, `archive_cmd`) receives the same env contract:
`DEPOT_ROOT_PATH` (the canonical repo path) and `DEPOT_WORKSPACE_NAME` (the worktree's dir name),
plus `DEPOT_PORT` for `dev_cmd`/`archive_cmd` specifically (from `ports.py`).

## Key invariants
- `DEPOT_PORT` must be **re-derivable without stored state** — `ports.py`'s hash-seeded
  allocation is why `archive_cmd` can clean up a port on a fresh Depot process that never saw
  the server start.
- The `DEPOT_*` env contract must reach every `setup_cmd`/`dev_cmd`/`archive_cmd` invocation —
  the per-project shell scripts in `projects/` depend on it unconditionally.
- `single_instance` enforcement currently lives in `DashboardScreen.action_run_dev` (UI layer),
  not in `ServerManager` — a caller that bypasses the screen bypasses the check. The
  agent-dashboard epic (task 08) moves this into the daemon as a server-side rule; don't assume
  it's enforced lower down until that lands.

## Tread carefully
- `src/depot/app.py` + `src/depot/screens/` — frozen; see `CLAUDE.md`'s transition note. Fix
  bugs, add nothing.
- `worktrees.py::remove_worktree` / the `shell=True` call sites — see `CLAUDE.md` hotspots.
- This document describes the **current TUI**, not the daemon being built in
  `specs/agent-dashboard/` — that epic's README carries its own architecture (daemon, tmux
  substrate, web shell). Update this file at cutover (epic task 11), not before.
