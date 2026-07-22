# Glossary — the domain language

The ubiquitous language of this codebase: what each core term **means here**. Be opinionated
— when several words exist for one concept, pick one and list the rest under `_Avoid_`.
Define what a term **is**, not what it does. Only terms specific to **this** domain.

**Project**:
An entry in the registry (`projects.yaml`): a repo Depot knows how to manage — its canonical
path, worktree root, and lifecycle commands.
_Avoid_: "repo" for this — reserve "repo" for the git repository path itself (`Project.repo`).

**Workspace**:
A single git worktree under a project's `worktree_root` — one branch, one checkout, one
directory — plus everything Depot attaches to it (chats, memory, setup runs, dev server).
The current term everywhere user-facing: API paths, UI, SQLite registry, CLI. Git-level code
(`worktrees.py`) still says `Worktree` for the raw git entity; same thing, lower layer.
_Avoid_: treating "workspace" as a future/spec-only term — the rename happened.

**Canonical checkout**:
A project's main clone (`Project.repo`) — worktrees are created from it and share its git
object store. Not itself a workspace Depot manages day-to-day.

**Chat**:
One agent (or shell) session in a workspace: a tmux session tagged `@depot_chat_id` with a
row in `chats`. Many concurrent chats per workspace is the normal case.
_Avoid_: "session" unqualified — say chat (Depot entity) or tmux session (substrate).

**Profile**:
A named way to launch a chat (`profiles:` in the registry): `launch` template, seeding mode,
`agent` flag, provider. See [configuration.md](configuration.md).

**Provider**:
The agent CLI behind a profile (claude, codex, …). `providers.py` adapters resolve
`launch: auto` to a real executable.

**Archive** vs **Trash**:
Archive = reversible flag (dimmed in the UI, nothing removed, no script). Trash = the
destructive path: `archive_cmd` (the pre-trash save hook), guarded chat kills, then
`git worktree remove --force`.
_Avoid_: "archive" for the destructive removal — that's trash.

**Dev server**:
A project's `dev_cmd` running in a `dev-<project>--<workspace>` tmux session tagged
`@depot_dev`, port-injected via `DEPOT_PORT`. Bounded by `single_instance`.

**`single_instance`**:
Per-project registry flag: `true` = one dev server for the whole project at a time (pinned
ports); `false` = one per workspace concurrently.

**`DEPOT_ROOT_PATH` / `DEPOT_WORKSPACE_NAME` / `DEPOT_PORT`**:
The env contract injected into every `setup_cmd`/`dev_cmd`/`archive_cmd`: canonical checkout
path, worktree directory name, and the deterministically derived port (`ports.py` —
re-derivable with no stored state, so cleanup agrees with a start it never saw).

**Workspace memory (`.workspace/`)**:
The portable, never-committed memory tree inside each worktree — `workspace.md` map,
scoping/spec docs, append-only history, artifacts. Owned by `src/depot/workspace/`; see
[data-model.md](data-model.md).
_Avoid_: confusing it with operational state (below) or with harness material.

**Operational state**:
Machine-local runtime records in the environment's state dir — SQLite `depot.db` (chats,
transitions, workspace registry, setup runs) + logs. Rebuildable-by-design: boot
reconciliation re-anchors it against live tmux.

**`workspace_id`**:
The UUID that *is* a workspace's identity, recorded in both `workspace.md` and the registry;
`identity.py` classifies alignment and `depot workspace repair` reconciles drift.

**State classifier**:
The monitor's per-chat verdict from pane state + output tail: running · idle · needs-input ·
done · crashed. Drives badges and push notifications; only runs on `agent: true` profiles.

**Harness travel (this repo's OTHER "harness")**:
`scripts/harness/{install,sync}.sh` move Davis's *uncommitted* agentic-harness files between
a project's canonical checkout and its worktrees (manifest: a marker block in
`.git/info/exclude`) — distinct from the committed harness this glossary belongs to
(`.claude/FLOOR.md`, `agent_docs/`, …) and from `.workspace/` memory. See
`scripts/harness/README.md`.
_Avoid_: assuming "harness" always means the committed one — check which is meant.
