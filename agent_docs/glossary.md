# Glossary — the domain language

The ubiquitous language of this codebase: what each core term **means here**. Be opinionated
— when several words exist for one concept, pick one and list the rest under `_Avoid_`. Define
what a term **is**, not what it does. Only terms specific to **this** domain — general
programming concepts (timeout, retry, cache) don't belong even if used heavily.

**Project**:
An entry in the registry (`projects.yaml`): a repo Depot knows how to manage — its canonical
path, where its worktrees live, and its `setup_cmd`/`dev_cmd`/`archive_cmd`.
_Avoid_: "repo" for this — reserve "repo" for the git repository path itself (`Project.repo`).

**Worktree** (code) / **workspace** (spec, future API):
A single git worktree under a project's `worktree_root` — one branch, one checkout, one
directory. The dataclass and today's code call this `Worktree`; the `specs/agent-dashboard/`
epic renames the same concept `workspace` throughout its API and UI. Both names refer to the
same entity during this transition — don't treat them as different things.

**Canonical checkout**:
A project's main, version-controlled clone (`Project.repo`) — the one worktrees are created
*from* and share a git object store *with*. Not itself a worktree Depot manages day-to-day.

**`DEPOT_ROOT_PATH`**:
Env var injected into every `setup_cmd`/`dev_cmd`/`archive_cmd`: the canonical checkout's path.

**`DEPOT_WORKSPACE_NAME`**:
Env var injected alongside `DEPOT_ROOT_PATH`: the current worktree's directory name.

**`DEPOT_PORT`**:
A port deterministically derived per `(project, worktree)` (`ports.py`), injected into
`dev_cmd`/`archive_cmd` so a dev server and its own cleanup agree on the same port without any
stored allocation table.

**`single_instance`**:
A per-project registry flag: `true` means only one dev server may run for that project at a
time (e.g. OAuth-redirect-pinned ports); `false` allows concurrent dev servers across worktrees.

**`setup_cmd` / `dev_cmd` / `archive_cmd`**:
The three lifecycle shell commands a project can define in the registry — run on worktree
creation, on-demand dev-server start, and pre-archive cleanup, respectively. All optional.

**Harness (this repo's OTHER one)**:
`lib/install-harness.sh` / `lib/sync-harness.sh` implement a *separate*, local-only harness-
travel mechanism (manifest in `.git/info/exclude`) — distinct from the committed harness this
glossary belongs to (`.claude/FLOOR.md`, `agent_docs/`, etc.). Don't conflate the two "harness"
concepts when reading code or docs here.
_Avoid_: assuming "harness" always means the committed one — check which script/dir is meant.
