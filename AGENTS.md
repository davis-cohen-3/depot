# depot — repo profile

This is the repo's PROFILE: its stack, structure, commands, conventions, and tuned hotspots.
It is the **single** profile — Codex reads this file natively and `CLAUDE.md` imports it, so a
fact lives here once and both providers see it. Do not restate any of it in `CLAUDE.md`.

## What this is
Depot — Davis's local-first web cockpit for git worktrees, native coding-agent terminals, dev
servers, and project context (replaced conductor.build). A launchd-supervised FastAPI daemon
drives tmux and SQLite; a React PWA renders the cockpit (desktop + phone over Tailscale);
`depot` is the operator CLI. The old Textual TUI is retired and removed. Depth on demand:
`agent_docs/` (start at its README).

## Stack
Python 3.12 (`.python-version`) · uv (package manager + lockfile) · FastAPI + uvicorn +
WebSockets · tmux (session substrate) · SQLite (operational state) · pydantic (input models) ·
pyyaml (registry). Frontend `web/`: React + Vite + TypeScript PWA, xterm.js terminals.
Checks: ruff + pytest + mypy (backend); prettier + eslint + tsc + vitest (frontend).

## Structure map
- `src/depot/` — CLI + shared services: `cli.py` (doctor/install/project), `config.py`
  (registry parsing), `project_registry.py` (project add), `worktrees.py` (git worktree
  mechanics + discovery), `ports.py` (deterministic `DEPOT_PORT`), `pr_status.py` (`gh`),
  `doctor.py`, `install.py` (launchd). Map: `src/depot/README.md`.
- `src/depot/daemon/` — the FastAPI daemon: `app.py` (HTTP/WS surface), `store.py` (SQLite),
  `tmux.py` (subprocess wrapper), `tree.py` (the `/api/tree` projection), `launch.py` +
  `reconcile.py` (session lifecycle), `dev_servers.py`, `bridge.py` (pty↔WS),
  `middleware.py` (Origin/Host + Tailscale identity guards), `events.py` (`/ws/events`).
- `web/` — the PWA cockpit (served by the daemon; talks REST + `/ws/events` + `/ws/term`).
- `config/projects.example.yaml` — tracked template for the machine-local registry
  (`~/.config/depot/projects.yaml`, gitignored). See `agent_docs/configuration.md`.
- `projects/<name>/{setup,run,archive}.sh` — per-project lifecycle scripts (`DEPOT_*` env
  contract).
- `scripts/` — `serve-setup.sh` (Tailscale Serve, Funnel forbidden) · `harness/` (local-only
  harness travel — NOT this committed harness; see its README).
- `specs/` — active specs + `backlog.md` (`specs/README.md` for the lifecycle) ·
  `agent_docs/` — architecture/code-map/glossary/data-model/configuration/deployment/testing
  + append-only ADRs. **`agent_docs/` is this repo's docs root** (the harness default `docs/`
  is deliberately not used here).

## Commands
- **Quality gate (defines "done"):** `make check` — ruff format/lint, pytest, contract-check,
  the web suite, and mypy (`make/gate.mk`). Never hand-roll the steps.
- **Bootstrap a fresh clone/worktree:** `make setup`. Manual prerequisite:
  `~/.config/depot/projects.yaml` must exist — copy `config/projects.example.yaml` and edit
  paths (`load_projects` raises `FileNotFoundError` without it). Run it before `make check` in
  a fresh worktree, or `contract-check` dies on a missing `web/node_modules`.
- **Changed an `/api/*` response model?** `make contract-sync` — `web/src/api-schema.json` and
  `web/src/api-types.ts` are generated and committed; never hand-edit them. The gate's
  `contract-check` step regenerates and fails on any drift.
- **Dev daemon:** `make daemon-dev` (port 33769, tmux socket `depot-dev`, auto-reload).
  Prod install/redeploy: `make install` / `make deploy` (`agent_docs/deployment.md`).
- **CLI:** `uv run depot {doctor,install,project} …`.
- **Cut a worktree:** `wt <project> --branch <b>` — never raw `git worktree add`. Every
  worktree lives in `<container>/worktrees/`; `wt` (and the WorktreeCreate hook, for worktrees
  Claude cuts itself) puts it there, runs `make setup`, and creates `.workspace/`.

## Conventions (enforced here)
- `from __future__ import annotations` + full type hints on every file. The hints are
  gate-enforced by `mypy --strict` over `src/` (`tests/` is not typechecked yet); the future
  import itself is convention.
- Frozen dataclasses for value objects (`Project`, `Profile`, `Worktree`, `DaemonEnv`, store
  rows); pydantic models with `extra="forbid"` for external inputs (CLI JSON, API bodies).
- Fallible sync operations return `(bool, str)`, not exceptions (`create_worktree`,
  `remove_worktree`, `tmux.new_session`); async paths let exceptions bubble.
- `subprocess.run(..., shell=True)` is deliberate for `setup_cmd`/`dev_cmd`/`archive_cmd` —
  user-authored shell strings from local config, not external input.
- Tests: per-file fixtures (`tests/conftest.py` holds only the tmux-leak guard); tmux tests use
  throwaway `depot-test-<uuid>` sockets, state goes to `tmp_path` (`agent_docs/testing.md`).

## Tuned hotspots (this repo)
Touching any of these escalates care regardless of task size. Beyond the convergent base set —
migrations · auth · payments · outbound-send (email/LLM/webhooks) · prod deploy · spend — the
risk surface *here* is:
- **The terminal WS path** (`/ws/term`, `daemon/bridge.py`, `daemon/launch.py`,
  `daemon/tmux.py`) — carries keystrokes into bypass-permissions agents. Input reaches the pty
  as raw bytes through `PtyBridge.write`; keep the `viewable` tag guard
  (`@depot_session_id`/`@depot_kind`/`@depot_chat_id`/`@depot_dev`) that decides what may be
  attached at all, and the launcher-command sanitization in `launch_session`.
- **Network exposure** (`daemon/middleware.py`, `scripts/serve-setup.sh`) — the Origin/Host
  allowlist, the `tailscale-user-login` identity guard on the 33767 gateway, and the
  tailnet-only rule; **Tailscale Funnel is forbidden** and asserted off.
- **Trash** (`daemon/app.py` trash route, `worktrees.py`) — the one destructive path. Order is
  guards → `archive_cmd` → kill owned sessions → `git worktree remove --force` → delete rows.
  The hook is the ONLY step allowed to abort; kills are tag-guarded; the dev-session recheck
  runs under both locks.
- **Worktree resolution** (`worktrees.py::status_of`, `daemon/app.py::worktree_or_404`) —
  turns a URL path segment into a filesystem path. Keep both guards: the route rejects
  separators and `.`/`..`, and `status_of` re-checks the name and requires a non-symlink
  direct child of `worktree_root`.
- **Prod deploy** (`install.py`, `make deploy`) — launchd bootstrap/bootout semantics;
  `DEPOT_TS_HOST` and `DEPOT_TS_OWNER_LOGIN` live only in the installed LaunchAgent plist and
  must survive reinstalls (`install.py::read_launch_agent_environment`).

## Working agreement
- Work on a **task branch**; never commit to the default branch. Ship via PR.
- A change is done only when `make check` passes **and** you ran the change and watched the
  intended behaviour work. Compiling is not working. **Never claim done on unrun code** — the full
  definition is owned by the `verify-before-done` skill.
- Match the surrounding code's structure and idiom. Comment the non-obvious *why*, never the *what*.
- Secrets are never committed. Config references `${VAR}`, never a value.
- **No reviewer runs automatically.** `reviewer` and `reviewer-security` run only when asked for.
- **Two modes.** Plan mode (interactive) resolves the design and writes the spec; build mode
  executes it and does NOT redesign. Spec not `ready`, or an unresolved design question?
  Hard-stop and hand back "blocked: design gap at &lt;X&gt;" rather than inventing the design.
- **Skill markers.** Every skill declares a `STARTER_CHARACTER`; while one is active, open each
  reply with its marker. No skill active → no marker.
