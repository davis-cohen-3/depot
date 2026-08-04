# Configuration

Depot reads the machine-local `~/.config/depot/projects.yaml` (or `DEPOT_CONFIG_PATH`). Copy the
tracked example and edit its paths. The registry is human-owned; `ProjectRegistryService` is the
atomic writer used by `depot project add` and the add-project form.

## `launchers:`

Each launcher has:

- `launch`: required non-empty opaque process command;
- `provider`: optional display metadata only;
- `kind`: `agent` or `terminal`, defaulting to `agent`.

Depot does not inspect commands, substitute `{prompt}`, resolve `launch: auto`, probe executables,
or add provider-specific environment. Session launch requests contain only project, worktree, and
launcher; the user types into the attached terminal.

## `projects:`

Each project has:

- `repo`: canonical Git checkout;
- `worktree_root`: directory containing managed Git worktrees;
- `dev_cmd`: optional opaque command for an explicitly started dev application;
- `single_instance`: default `true`, limiting one dev app per project.

Legacy `setup_cmd` and `archive_cmd` values are ignored by the active model and are never executed
or returned to the browser. Worktree creation is Git-only; trash is a confirmed guarded Git
operation with no archive hook.

## Environment

Agent sessions receive only `DEPOT_ENV`, `DEPOT_PROJECT`, `DEPOT_WORKTREE`, and
`DEPOT_SESSION_ID`. Dev apps additionally receive deterministic `DEPOT_PORT`. The retired
`DEPOT_ROOT_PATH` and `DEPOT_WORKSPACE_NAME` harness-travel contract is not injected.

Production phone access also stores `DEPOT_TS_HOST` and `DEPOT_TS_OWNER_LOGIN` in the local
LaunchAgent environment. The latter is consumed only by the dedicated Tailscale gateway; it is
not exposed in API projections.
