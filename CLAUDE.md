# depot — repo profile

> Two parts: the **PROFILE** below (this repo's stack, structure, commands, conventions, tuned
> hotspots) and the **FLOOR** — the repo-agnostic must-always-fire rules, imported just below
> from `.claude/FLOOR.md`, inherited byte-identical and never edited per repo. The `adopt-harness`
> skill generates this PROFILE and ships the FLOOR untouched.

@.claude/FLOOR.md

## What this is
Depot — Davis's local-first web cockpit for git worktrees, native coding-agent terminals, dev
servers, and project context (replaced conductor.build). A launchd-supervised FastAPI daemon
drives tmux and SQLite; a React PWA renders the cockpit (desktop + phone over Tailscale);
`depot` is the operator CLI; `.workspace/` is per-worktree portable memory. The old Textual
TUI is retired and removed. Depth on demand: `agent_docs/` (start at its README).

## Stack
Python 3.12 (`.python-version`) · uv (package manager + lockfile) · FastAPI + uvicorn +
WebSockets · tmux (session substrate) · SQLite (operational state) · pydantic (input models) ·
pyyaml (registry). Frontend `web/`: React + Vite + TypeScript PWA, xterm.js terminals.
Checks: ruff + pytest + mypy (backend); prettier + eslint + tsc + vitest (frontend).

## Structure map
- `src/depot/` — CLI + shared services: `cli.py` (doctor/install/project/workspace),
  `config.py` (registry parsing), `project_registry.py` (project add), `providers.py`
  (agent-CLI resolution), `worktrees.py` (git worktree mechanics), `ports.py` (deterministic
  `DEPOT_PORT`), `pr_status.py` (`gh`), `doctor.py`, `install.py` (launchd). Map:
  `src/depot/README.md`.
- `src/depot/daemon/` — the FastAPI daemon: `app.py` (HTTP/WS surface), `store.py` (SQLite),
  `tmux.py` (subprocess wrapper), monitor/classify/notify (state → badges → push),
  launch/reconcile (chat lifecycle), bridge (pty↔WS), middleware (Origin/Host guard).
- `src/depot/workspace/` — portable `.workspace/` memory: service/codec/validate/identity/
  transactions.
- `web/` — the PWA cockpit (served by the daemon; talks REST + `/ws/events` + `/ws/term`).
- `config/projects.example.yaml` — tracked template for the machine-local registry
  (`~/.config/depot/projects.yaml`, gitignored). See `agent_docs/configuration.md`.
- `projects/<name>/{setup,run,archive}.sh` — per-project lifecycle scripts (`DEPOT_*` env
  contract).
- `scripts/` — `serve-setup.sh` (Tailscale Serve, Funnel forbidden) · `harness/` (local-only
  harness travel — NOT this committed harness; see its README).
- `specs/` — active specs + `backlog.md` (`specs/README.md` for the lifecycle) ·
  `agent_docs/` — architecture/code-map/glossary/data-model/configuration/deployment/testing
  + append-only ADRs.

## Commands
- **Quality gate (defines "done"):** `make check` — ruff format/lint, pytest, and the web
  suite (`make/gate.mk`). Never hand-roll the steps.
- **Bootstrap a fresh clone/worktree:** `make setup`. Manual prerequisite:
  `~/.config/depot/projects.yaml` must exist — copy `config/projects.example.yaml` and edit
  paths (`load_projects` raises `FileNotFoundError` without it).
- **Changed an `/api/*` response model?** `make contract-sync` — `web/src/api-schema.json` and
  `web/src/api-types.ts` are generated and committed; never hand-edit them. The gate's
  `contract-check` step regenerates and fails on any drift.
- **Dev daemon:** `make daemon-dev` (port 33769, tmux socket `depot-dev`, auto-reload).
  Prod install/redeploy: `make install` / `make deploy` (`agent_docs/deployment.md`).
- **CLI:** `uv run depot {doctor,install,project,workspace} …`.

## Conventions (enforced here)
- `from __future__ import annotations` + full type hints on every file. The hints are
  gate-enforced by `mypy --strict` over `src/` (`tests/` is not typechecked yet); the future
  import itself is convention.
- Frozen dataclasses for value objects (`Project`, `Profile`, `Worktree`, `DaemonEnv`, store
  rows); pydantic models with `extra="forbid"` for external inputs (CLI JSON, API bodies).
- Fallible sync operations return `(bool, str)`, not exceptions (`create_worktree`,
  `remove_worktree`, `tmux.new_chat_session`); async paths let exceptions bubble.
- `subprocess.run(..., shell=True)` is deliberate for `setup_cmd`/`dev_cmd`/`archive_cmd` —
  user-authored shell strings from local config, not external input.
- Tests: per-file fixtures (no conftest); tmux tests use throwaway `depot-test-<uuid>`
  sockets, state goes to `tmp_path` (`agent_docs/testing.md`).

## Tuned hotspots (this repo)
Beyond the base set in the FLOOR (migrations · auth · payments · outbound-send · prod deploy ·
spend), the risk surface *here* is:
- **The terminal WS path** (`/ws/term`, `daemon/launch.py`, `daemon/tmux.py::send_keys`) —
  types into bypass-permissions agents. Keep: `-l --` literal send-keys, seed sanitization,
  the `@depot_chat_id`/`@depot_dev` viewable guard, unquoted-`{prompt}` rejection.
- **Network exposure** (`daemon/middleware.py`, `scripts/serve-setup.sh`) — Origin/Host
  allowlist and the tailnet-only rule; **Tailscale Funnel is forbidden** and asserted off.
- **Trash** (`daemon/app.py` trash route, `worktrees.py::remove_worktree`) — the one
  destructive path: `archive_cmd` must succeed before `git worktree remove --force`; kills
  are tag-guarded; dev-session TOCTOU recheck; kill-before-tombstone ordering.
- **Workspace identity repair** (`workspace/identity.py`) — a misapplied repair rewrites
  identity; preview-then-`--apply` only, blockers respected.
- **Outbound push** (`daemon/notify.py`) — metadata-only by construction; never let pane
  output reach a notification.
- **Prod deploy** (`install.py`, `make deploy`) — launchd bootstrap/bootout semantics;
  `DEPOT_TS_HOST` must survive reinstalls.
