# src/depot — orientation

Where to start reading, by boundary. Per-module detail:
[agent_docs/code-map.md](../../agent_docs/code-map.md); system shape:
[agent_docs/architecture.md](../../agent_docs/architecture.md).

- **CLI / operator surfaces** — `__init__.py` (console-script entry) → `cli.py` (argparse:
  `doctor` · `install` · `project add` · `workspace …`), backed by `doctor.py` (diagnostics)
  and `install.py` (launchd LaunchAgent, [deployment](../../agent_docs/deployment.md)).
- **Machine-local configuration & project registry** — `config.py` parses
  `~/.config/depot/projects.yaml` into `Project`/`Profile`; `project_registry.py` is the only
  programmatic writer. Schema and ownership:
  [configuration](../../agent_docs/configuration.md).
- **Git worktree mechanics** — `worktrees.py` (discover / create+setup / archive-hook /
  force-remove), `ports.py` (stateless `DEPOT_PORT` derivation), `pr_status.py` (`gh` create
  + status).
- **Daemon: API, runtime, operational state** — `daemon/` is the long-running FastAPI
  process: `app.py` (HTTP/WS surface) · `store.py` (SQLite,
  [data-model](../../agent_docs/data-model.md)) · `tmux.py` + `bridge.py` (session substrate,
  terminals) · `monitor.py`/`classify.py`/`notify.py` (chat states → push) ·
  `launch.py`/`reconcile.py` (chat lifecycle) · `middleware.py`/`confine.py` (the security
  boundary).
- **Provider resolution** — `providers.py` maps a profile's provider (claude, codex, …) to a
  real executable, including `launch: auto` discovery.
- **Portable workspace memory** — `workspace/` implements `.workspace/` (init / orient /
  validate / checkpoint / history / identity repair) behind `depot workspace` and the
  daemon's memory endpoints; layout and invariants:
  [data-model](../../agent_docs/data-model.md).
