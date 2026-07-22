# Configuration — the machine-local registry

Depot's one config file is `~/.config/depot/projects.yaml` (override with
`DEPOT_CONFIG_PATH`, or `--config` on the CLI). It is **machine-local and gitignored** —
every value in it is about *this* machine: absolute repository paths, worktree roots, and
script locations. Parsed by `src/depot/config.py` into frozen `Project` / `Profile` values.

## Why `config/projects.example.yaml` is tracked

The tracked example bootstraps a new machine (`cp config/projects.example.yaml
~/.config/depot/projects.yaml`, then edit paths) and is the schema's living documentation —
`tests/test_config.py` parses it with the real loader, so it cannot drift from what the code
reads. `load_projects()` raises `FileNotFoundError` pointing at it when the registry is
missing.

## Provider profiles — `profiles:`

How Depot launches a chat. Each profile:

- `launch` — shell command template. A seeded prompt is `shlex.quote`d into `{prompt}`
  (`seed_via: arg`); `{prompt}` must sit **unquoted** in the template — wrapping it in quotes
  reopens shell injection from a web-supplied string, and `config.py` rejects such templates
  at load time. `launch: auto` asks the built-in provider adapter (`src/depot/providers.py`)
  to discover the executable (claude on `PATH`; codex on `PATH`, then the ChatGPT.app
  bundle); explicit commands are validated but taken as-is.
- `seed_via` — `arg` (prompt substituted into the command) or `send_keys` (CLI has no prompt
  argument: the chat launches bare and the sanitized prompt is typed in once the session is
  ready; such templates must not contain `{prompt}`).
- `agent` — default `true`: the state classifier runs on the session (badges + push on
  needs-input/done). `false` for plain shells and non-agent sessions so a shell at its prompt
  is never classified or notified on.
- `provider` — defaults to the profile name for agent profiles; selects the adapter.
- `orient_via` — how workspace orientation reaches the session: `hook` (claude — a
  SessionStart hook runs `depot workspace orient`), `seed` (prepended to the first prompt),
  or `none`. Defaults: non-agent → `none`, claude → `hook`, other agents → `seed`.

## Projects — `projects:`

One entry per repo Depot manages:

- `repo` — the **canonical checkout** (the clone worktrees are created from). `~` expands.
- `worktree_root` — where this project's worktrees live (one directory per workspace).
- `setup_cmd` / `dev_cmd` / `archive_cmd` — optional, user-authored shell strings, run with
  `cwd` = the worktree and the `DEPOT_*` env contract (`DEPOT_ROOT_PATH`,
  `DEPOT_WORKSPACE_NAME`, plus `DEPOT_PORT` for dev/archive). They are deliberately executed
  with `shell=True` — local, self-authored config, not external input. `archive_cmd` is the
  pre-**trash** save hook (runs right before `git worktree remove --force`); the reversible
  archive action runs no script. The actual scripts live in this repo under
  `projects/<name>/`.
- `single_instance` — default `true`: only one dev server may run for the project at a time
  (e.g. ports pinned for OAuth redirect allowlists); `false` allows one dev server per
  worktree concurrently.

## Who writes the file

The human owns the file and hand-edits are normal. Programmatic registration goes through
`ProjectRegistryService` (`src/depot/project_registry.py`) — used by both `depot project add
--input <json>` and the cockpit's add-project form (`POST /api/projects`). It validates the
name and repo (local path, or a GitHub repository cloned to a destination first), defaults
`worktree_root` to `~/workspaces/<name>`, then appends the project under an exclusive lock
(a sibling `projects.yaml.lock` flock) and writes atomically (temp file + fsync +
`os.replace`). Note: programmatic writes re-serialize the whole document with
`yaml.safe_dump`, so hand-written comments do not survive a registration.

Profiles have no programmatic writer — they are hand-edited only.
