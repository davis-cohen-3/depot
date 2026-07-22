# depot — repo profile

> Two parts: the **PROFILE** below (this repo's stack, structure, commands, conventions, tuned
> hotspots) and the **FLOOR** — the repo-agnostic must-always-fire rules, imported just below
> from `.claude/FLOOR.md`, inherited byte-identical and never edited per repo. The `adopt-harness`
> skill generates this PROFILE and ships the FLOOR untouched.

@.claude/FLOOR.md

## What this is
Depot — a personal terminal dashboard for managing git worktrees, dev servers, and PRs across
Davis's projects (replaces conductor.build). Currently a single-pane Textual TUI.

> **In transition.** `src/depot/app.py` + `src/depot/screens/` are FROZEN (bugfix-only) — Depot
> is being rebuilt into a daemon + web-shell agent-session cockpit per the
> `specs/agent-dashboard/` epic. Do not add TUI features; `worktrees.py` / `config.py` /
> `servers.py` / `pr_status.py` survive into the daemon and are safe to extend.

## Stack
Python 3.12 (`.python-version`) · uv (package manager + lockfile) · FastAPI + tmux (the daemon) ·
Textual (legacy TUI, frozen) · pyyaml (config parsing). No typecheck tool configured yet.
Frontend: `web/` (React/Vite/TypeScript PWA) is built and shipping — agent-dashboard task 04
extends it, it is no longer "yet to arrive".

## Structure map
- `src/depot/config.py` — project registry, loaded from `~/.config/depot/projects.yaml`
- `src/depot/worktrees.py` — git worktree discovery/create/remove
- `src/depot/servers.py` — dev-server lifecycle (asyncio subprocess; still live, slated for
  retirement in favor of tmux sessions per agent-dashboard task 08, not yet removed)
- `src/depot/daemon/` — the FastAPI daemon (HTTP + WebSocket) driving the web cockpit over tmux;
  `app.py` is the endpoint surface, `store.py` the SQLite manifest, `tmux.py` the subprocess wrapper
- `web/` — React/Vite/TypeScript PWA cockpit (built, shipping; served by / talks to the daemon)
- `src/depot/ports.py` — deterministic `DEPOT_PORT` allocation per (project, worktree)
- `src/depot/pr_status.py` — `gh pr view` status, non-blocking
- `src/depot/screens/` — Textual UI (FROZEN — see transition note above)
- `config/projects.example.yaml` — tracked template; the real registry is gitignored,
  machine-local
- `projects/<name>/{setup,run,archive}.sh` — per-project shell scripts, driven by the `DEPOT_*`
  env contract
- `lib/{install,sync}-harness.sh` — a SEPARATE local-only harness-travel mechanism (not this
  committed harness) — its manifest lives in `.git/info/exclude`; don't confuse the two
- `specs/agent-dashboard/` — the active v1 rebuild epic (11 sub-specs, ready to build)
- `docs/roadmap/` — vision-level specs; superseded by the epic above on UI direction

## Commands
- **Quality gate (defines "done"):** `make check` — runs this repo's real checks (set in
  `make/gate.mk`). Never hand-roll the steps; the gate is the single source of "done".
- **Bootstrap a fresh clone/worktree:** `make setup` — installs deps + provisions env so the
  gate and the app work in a fresh checkout. Manual prerequisite: `~/.config/depot/projects.yaml`
  must exist (gitignored, machine-local) — the app raises `FileNotFoundError` without it; copy
  `config/projects.example.yaml` and edit the paths for this machine.

## Conventions (enforced here)
- `from __future__ import annotations` + full type hints on every file (not yet gate-enforced —
  no typechecker is configured; see `make/gate.mk`).
- Frozen dataclasses for value objects (`Project`, `Worktree`, `ServerHandle`) — no plain classes.
- Fallible sync operations return `(bool, str)`, not exceptions (`create_worktree`,
  `remove_worktree`); async operations let exceptions bubble.
- `subprocess.run(..., shell=True)` is deliberate for `setup_cmd`/`dev_cmd`/`archive_cmd` — these
  are user-authored shell strings from local config, not external input.

## Tuned hotspots (this repo)
Beyond the base set in the FLOOR (migrations · auth · payments · outbound-send · prod deploy ·
spend), the risk surface *here* is:
- `worktrees.py::remove_worktree` — runs `archive_cmd` (shell=True) then `git worktree remove
  --force`; a failed archive can silently precede a forced, irreversible removal.
- `worktrees.py` / `servers.py` shell=True call sites — safe today (local, self-authored config)
  but becomes a real injection surface the moment config stops being hand-edited by Davis;
  revisit if that assumption ever changes.
- `specs/agent-dashboard/` sub-specs already flag their own hotspots (WS keystroke injection,
  Origin/Host validation, path traversal) — those apply once the daemon exists, not yet.
