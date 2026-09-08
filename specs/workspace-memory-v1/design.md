> **Superseded (2026-08-03):** Historical design only. Do not implement the workspace service,
> provider adapters, semantic SQLite registry, or harness integration described here. Follow
> [`specs/control-plane-v1/README.md`](../control-plane-v1/README.md) instead.

# Depot workspace memory v1 design

## Approach

Build workspace memory as a framework-independent Python application service shared by the
installed CLI and the FastAPI daemon. The portable semantic authority remains the closed,
untracked `.workspace/` tree; SQLite/tmux/global state own only operational identity, action
delivery, setup, archive indexing, and UI projections. Native Claude Code, Codex CLI, and later
providers continue to run unchanged in tmux, with thin adapters that supply identity and invoke a
provider-neutral orientation skill.

This boundary is recorded in
[ADR 0001](../../agent_docs/adr/0001-separate-workspace-memory-from-operational-state.md):
portable semantic memory belongs in `.workspace/`, while Depot's database and runtime own only
operational coordination.

The implementation is an additive migration from Depot's current daemon/web shell:

- add a stable operational workspace registry and bind existing/new chats to it;
- add a reusable `depot.workspace` package for parsing, validation, mutation, transaction
  recovery, archive, restore, and safe worktree lifecycle;
- expose the settled semantic operations through `depot workspace` and focused API routes;
- add a read-only workspace pane and human-requested checkpoint/handoff workflows;
- replace the current archive flag with enhanced Archive/Reopen backed by verified snapshots;
- replace unconditional force-trash with preservation and Git-recovery preflights;
- migrate the harness only after the new command/orientation path works end to end.

This direction is supported by current prior art without copying its provider architecture:

- [Paseo's workspace registry](https://github.com/getpaseo/paseo/blob/c9bcfa7638a8d3fb4b29784938d3c0f04e84f79b/docs/data-model.md#7-workspace-registry)
  uses opaque workspace identity separate from filesystem placement and treats agents as children.
- [Conductor workspaces](https://www.conductor.build/docs/concepts/workspaces-and-branches) fetch
  a remote base before creation, while its
  [FAQ](https://www.conductor.build/docs/faq) confirms it injects its own prompts; Depot deliberately
  preserves native CLI behavior beyond explicit orientation.
- [Git's worktree porcelain contract](https://git-scm.com/docs/git-worktree) provides stable
  discovery and safe refusal semantics that Depot should wrap rather than replace.
- [Claude SessionStart hooks](https://code.claude.com/docs/en/hooks) provide a native concise
  orientation seam; other providers receive the same skill through a launch seed.

## Requirement coverage

| Requirement | Design coverage |
|---|---|
| REQ-001 | Filesystem contract; workspace identity and targeting; initialization |
| REQ-002 | Operational schema; chat launch and reconciliation |
| REQ-003 | Orientation and provider adapters |
| REQ-004 | Bounded documents and history |
| REQ-005 | Checkpoint transaction and optimistic concurrency |
| REQ-006 | Decision append path and promotion boundary |
| REQ-007 | Handoff transaction and action orchestration |
| REQ-008 | Validation, errors, and recovery |
| REQ-009 | CLI contract and application-service boundary |
| REQ-010 | Artifact capture and limits |
| REQ-011 | Fresh-base creation and setup lifecycle |
| REQ-012 | Read-only workspace pane |
| REQ-013 | Workspace action queue and native prompt injection |
| REQ-014 | Archive snapshots and Reopen |
| REQ-015 | Restore and fork |
| REQ-016 | Safe Trash preflight |
| REQ-017 | Parent/child operational relationship |
| REQ-018 | Synthesis-first promotion and spec move |
| REQ-019 | Store/harness migration and compatibility |
| REQ-020 | Test seams and end-to-end verification |

## Architecture

### Workspace application package

Add a framework-independent package, with no FastAPI or React knowledge:

```text
src/depot/workspace/
  __init__.py
  errors.py          WorkspaceError + stable codes
  models.py          typed semantic/operational value objects
  paths.py           Git-root discovery, identity, confinement, lock paths
  codec.py           strict parse/render of settled Markdown contracts
  templates.py       packaged settled document templates
  validate.py        report-only structural/referential validation
  transactions.py    flock, staging, journal, recovery, atomic replace
  service.py         semantic command/application operations
  archive.py         snapshot, manifest, restore, fork
```

`WorkspaceService` receives explicit dependencies: `Store`, Depot state directory, clock, ID
factory, and Git runner. Unit tests substitute deterministic clocks/IDs and fault injection.
FastAPI routes call the service from `asyncio.to_thread`; the CLI calls it directly. HTTP and CLI
translate the same `WorkspaceError(code, message, path=None, details={})` rather than reimplementing
business rules.

### Interface layers

- `src/depot/cli.py` is an `argparse` dispatcher. While the Textual cutover remains incomplete,
  no arguments delegate to the legacy app and `workspace` enters the new CLI. After cutover,
  no-argument behavior becomes help; the semantic subcommands do not change.
- `src/depot/daemon/app.py` should route workspace behavior through a focused router/service rather
  than adding more inline logic to the existing large controller.
- The React shell adds one `workspace` pane kind next to terminal/diff/markdown and calls API
  projections/actions backed by the same service.
- Canonical skill content is provider-neutral. Claude's project SessionStart hook invokes
  orientation; Codex and other profiles seed a one-line instruction to invoke the same skill.
  Provider launch commands remain the user's configured commands.

### Operational control plane

SQLite is the single-writer-style operational index but now has multiple processes (daemon plus
agent CLIs). Every connection sets a busy timeout, uses explicit transactions, and keeps writes
short. Filesystem mutations additionally use `fcntl.flock` on a global lock keyed by resolved
worktree identity before initialization and by stable workspace ID afterward. The existing
per-workspace `asyncio.Lock` remains useful for daemon request ordering but is not the authority.

Tmux remains the runtime substrate. Chat sessions receive `DEPOT_CHAT_ID`,
`DEPOT_WORKSPACE_ID`, `DEPOT_ENV`, `DEPOT_ROOT_PATH`, and `DEPOT_WORKSPACE_NAME`, plus
`@depot_chat_id` and `@depot_workspace_id` session options. The additional tag lets reconciliation
recover the immutable association independently of cwd or a mutable worktree name.

## Contracts and data

### Portable filesystem contract

The active semantic root is exactly:

```text
.workspace/
  workspace.md
  scoping/
    brief.md
    thoughts.md
    research.md
  spec/
    requirements.md
    design.md
    plan.md
  history/
    <utc>-checkpoint-<uuid>.md
    <utc>-decision-<uuid>.md
    <utc>-handoff-<uuid>.md
  artifacts/
    <utc>-<sanitized-description>.<ext>
```

Only `workspace.md` is automatic. Empty optional directories are removed. Files are UTF-8
Markdown except untyped artifact bytes. History/artifacts are immutable application records;
unknown entries, nested artifact directories, directories/symlinks in artifacts, and symlinked
contract documents are invalid. Messaging remains absent from the implemented contract; its
record/transport design is deferred to a later schema version.

`workspace.md` frontmatter has exactly `schema`, `workspace_id`, `state`, `created_at`, and
`updated_at`; lifecycle values are `active`, `blocked`, `completed`, and `abandoned`. Its body has
one title and the ordered H2 sections `Objective`, `Active documents`, `Current position`,
`Next milestone`, `Blockers`, and `Recent records`. The parser requires exact unique headings and
does not attempt a general Markdown AST. `schema` starts at `1`.

The optional living-document contracts are encoded as package templates:

- `scoping/brief.md`: Problem; Desired outcome; Scope/In/Out; Constraints; Open questions.
- `scoping/thoughts.md`: one chronological number line using QUESTION, IDEA, CONSTRAINT, INSIGHT,
  or RESOLUTION entries.
- `scoping/research.md`: Scoping research plus repeated Research question/Finding/Evidence/
  Limitations blocks.
- `spec/requirements.md`: Problem; Actors and use cases; Goals; Non-goals; Constraints;
  Requirements with stable REQ IDs; Open questions.
- `spec/design.md`: Approach; Requirement coverage; Architecture; Contracts and data; Behavior and
  edge cases; Integration and test seams; Operational considerations; Open questions.
- `spec/plan.md`: `status` frontmatter (`draft`, `ready`, `in_progress`, `completed`); Execution
  strategy; Tasks with stable TASK IDs/status/requirements/design/dependencies/outcome/work/done
  when/verification; Open questions.

History records use collision-resistant UUID4 identity and filenames beginning with a sortable
microsecond UTC timestamp. Their fixed bodies are:

- checkpoint: author plus Progress, Resulting position, Next milestone, Blockers, Related;
- decision: author plus Context, Decision, Rationale, Alternatives considered, Consequences,
  Supersedes, Related;
- handoff: source chat plus Assignment, Paired checkpoint, Resume here, Session-only context,
  Relevant pointers.

The filename owns ID/type/time. The containing workspace owns workspace identity. Only handoff
frontmatter carries the machine relationships needed for exact source/checkpoint resolution.

### Operational SQLite schema

Use additive migration and retain old columns/tables until cutover:

```sql
CREATE TABLE workspaces (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  name TEXT NOT NULL,
  repo_path TEXT,
  worktree_path TEXT,
  parent_workspace_id TEXT,
  parent_task_id TEXT,
  registered_at TEXT NOT NULL,
  initialized_at TEXT,
  set_aside_at TEXT,
  retired_at TEXT,
  setup_override TEXT
);

ALTER TABLE chats ADD COLUMN workspace_id TEXT;

CREATE TABLE chat_handoffs (
  chat_id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  handoff_id TEXT NOT NULL,
  attached_at TEXT NOT NULL
);

CREATE TABLE workspace_actions (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  source_chat_id TEXT NOT NULL,
  kind TEXT NOT NULL,
  status TEXT NOT NULL,
  successor_profile TEXT,
  checkpoint_id TEXT,
  handoff_id TEXT,
  error TEXT,
  created_at TEXT NOT NULL,
  updated_at TEXT NOT NULL
);

CREATE TABLE setup_runs (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  command TEXT NOT NULL,
  status TEXT NOT NULL,
  log_path TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  exit_code INTEGER
);

CREATE TABLE workspace_archives (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  path TEXT NOT NULL,
  content_digest TEXT NOT NULL,
  created_at TEXT NOT NULL,
  source_branch TEXT,
  source_commit TEXT,
  valid INTEGER NOT NULL
);
```

Application invariants enforce one non-retired registration per worktree path and one live
worktree per workspace ID. Existing `(project, workspace-name)` pairs are assigned operational IDs
and existing chats are backfilled before the application requires `workspace_id`; worktrees with
no `.workspace/` remain `initialized_at = NULL` until the developer provides title/objective.
Orphan/missing-worktree chat pairs receive an operational stub ID so every chat stays visible, but
semantic commands correctly report unavailable memory.

Existing `archived_workspaces` rows backfill `set_aside_at`. They do not fabricate a verified
snapshot. The old table remains readable during one compatibility release and is no longer written
after migration.

### CLI contract

The root form is `depot workspace [--root PATH] [--json] <command>`. Mutation payloads use
`--input -|PATH`; bounded enum arguments such as `document ensure spec-plan` and record IDs remain
ordinary arguments. Authorship is inferred from `DEPOT_CHAT_ID`/`DEPOT_WORKSPACE_ID`; a direct
local command uses `human:<configured-user-id>`, with the OS username as the migration default.

JSON success is `{"ok": true, "data": {...}}`. JSON failure is written to stderr as
`{"ok": false, "error": {"code": "...", "message": "...", "path": null,
"details": {...}}}` and exits nonzero. Human mode prints the same meaning concisely. Unknown
input fields are forbidden by command-specific Pydantic models.

Command ownership remains:

- bootstrap/read: `init`, `register`, `orient`, `validate`, `history list/show`;
- semantic writes: `checkpoint`, `decision`, `handoff`;
- bounded resources: `document ensure`, `artifact add`, `spec promote`;
- human lifecycle: `archive`, `restore`.

Reopen, fork, safe Trash, continuation launch, setup retry, and action cancellation are UI/API
application operations rather than agent workflow commands. No generic setter/writer/repair,
message command, Git publication, or destructive agent command is added.

### Cross-process transaction contract

Lock files and transaction staging live under `<state-dir>/workspace-locks/` and
`<state-dir>/workspace-operations/`, never inside the closed semantic tree. A multi-file operation:

1. discovers/validates identity and acquires the OS lock;
2. recovers or rejects any earlier journal for the same workspace;
3. validates semantic input and the expected map timestamp;
4. renders every after-image into global staging and fsyncs files/directories;
5. writes a journal containing operation ID, before hashes, after hashes, target paths, and phase;
6. installs immutable records/targets, then atomically replaces `workspace.md` as the semantic
   commit point;
7. completes cleanup (for example removing the local promoted spec), marks complete, and removes
   staging/journal.

Before the map commit point, recovery rolls back newly installed outputs when their hashes still
match the journal. After it, recovery rolls forward cleanup. Unexpected external edits produce
`recovery_conflict` and preserve all material for manual inspection. Single-file exclusive creates
(decision, document, artifact) use `O_EXCL`/atomic rename under the same lock without a journal.
Archive holds the lock while inventorying so it never copies a half-checkpointed tree.

### Archive manifest

Snapshots live at:

```text
<state-dir>/workspaces/<workspace-id>/archives/<archive-id>/
  archive.json
  .workspace/
```

Depot writes into a temporary sibling directory and renames it only after copy, inventory, SHA-256
checksums, and verification. `archive.json` contains schema version, archive/workspace IDs,
created time, project/repository/source worktree, branch/commit, parent/task relationship,
validation report, content digest, and per-file size/hash. The manifest is sufficient to rebuild
`workspace_archives`. Equal content digest deduplicates repeated Archive actions.

Artifact capture defaults to 104,857,600 bytes per file, configured through Depot environment or
global config; agent JSON cannot override it. Archive always preserves already-present artifacts
regardless of the current capture ceiling.

## Behavior and edge cases

### Initialization, discovery, and registration

- Default discovery uses `git rev-parse --show-toplevel` and Git common-directory identity, stops
  at the containing worktree, and matches the registered resolved root. `--root` must itself be a
  Git worktree root or resolve within one.
- Creation resolves the operational workspace ID first, then initializes the map and registration
  as one journaled operation. Existing memory returns `workspace_already_exists`; an existing
  registration without memory supplies its ID to `init`.
- `register` accepts only a structurally valid existing map whose ID is not live elsewhere. It
  writes no semantic file.
- `.workspace/` is added to a managed marker in the Git common-dir `info/exclude`, preserving the
  current harness-travel manifest rather than editing project `.gitignore` files.

### Orientation and provider adapters

`orient` returns a small typed projection and the exact handoff attached to the caller chat. It
does not open active documents. `workspace-orient` applies launch priority and reads only the
selected handoff/task pointers. Claude's existing `spec-session-orient.sh` becomes a fail-open thin
SessionStart adapter around this command. Profiles gain optional `provider` and
`orient_via = hook|seed|none`; Codex defaults to a native initial seed, Claude to the hook, and
unknown agent profiles to seed. The seed requests the skill and retains the developer's explicit
prompt unchanged after it. Reattaching desktop/phone to the same tmux session does not reorient or
create a new chat.

Depot packages the three new skills plus updated handoff content as one canonical source. The
installation/adoption path places them in provider-native skill locations; repository-specific
workflow-skill edits remain thin routing clauses. Agents invoke `${DEPOT_CLI:-depot}` so managed
sessions can use an injected stable executable path while normal terminals use the installed
command.

### Documents, artifacts, decisions, and checkpoints

- `document ensure` creates one packaged template and parent directory if absent; an existing file
  is returned untouched.
- `artifact add` rejects missing files, directories, symlinks, size violations, destination
  collisions, and descriptions that cannot sanitize to a safe nonempty name.
- `decision` validates same-workspace supersession and appends without map churn. Proposals remain
  in thoughts.
- `checkpoint` compares the caller's `expected_updated_at` after acquiring the lock. On conflict,
  the skill reorients, semantically reconciles the new map, and resubmits; the CLI never performs a
  blind automatic merge.
- Direct edits are allowed but become visible to validation/concurrency checks. Depot never
  watches ordinary edits and never checkpoints them automatically.

### Handoff and human-requested actions

`handoff` validates optional TASK identity from the active plan, precomputes checkpoint/handoff
IDs, and commits both files plus the map in one transaction. It can run manually or complete an
exact `workspace_actions` request supplied as a mechanical `--action` argument.

The UI action flow is:

1. Developer chooses a source chat and action (`checkpoint`, `checkpoint_close`, or
   `handoff_continue`; the latter also chooses successor profile).
2. Depot inserts a queued action. When the classifier reports `needs-input`, the daemon uses the
   existing sanitized literal send-keys path to inject one canonical skill/action-ID prompt and
   marks it `injected`.
3. The agent skill invokes the matching CLI command. The service verifies action kind, source
   chat, workspace, and pending status, commits semantic files, and marks `completed` with IDs.
4. The daemon action runner observes completion: it closes only the guarded source session when
   requested, or creates a same-workspace successor, records the exact `chat_handoffs` attachment,
   launches the selected profile, publishes an event, and preserves the predecessor.

Queued/injected actions are cancellable until semantic completion. Failure records an explanation
and permits explicit retry; it never guesses content from terminal output. This queue is strictly
human-initiated workspace lifecycle, not the deferred agent-message transport.

### Fresh-base creation and setup

`worktrees.py` moves from directory scanning/implicit canonical HEAD to `git worktree list
--porcelain -z`, explicit repository identity, `git fetch origin --prune`, and exact base
resolution. Ordinary creation uses the configured remote default (`origin/main` by default).
Dependent creation accepts one explicit committed ref. Fetch/base failure leaves no worktree.

After Git add and semantic initialization, setup starts asynchronously. Its command is the
per-workspace override or project `setup_cmd`; output is appended to a global log and also streamed
as lossy events. The tree reads authoritative state from `setup_runs`. Agent launch is disabled
while pending/running/failed unless the developer records `open_anyway`; retry creates a new run
and retains old logs. A setup failure never deletes the worktree.

### Workspace pane

The tree adds workspace ID, memory-initialized/state, setup state, parent/task, and snapshot count.
Selecting the workspace-memory affordance opens `WorkspacePane`, which fetches a single read model:
map projection, active links, recent records, validation issues, relationship links, snapshot
summaries, and allowed actions. It reuses the existing safe Markdown/file viewer for document
content. Desktop panes continue to compose in the grid; mobile uses the existing tree-or-one-pane
navigation.

The pane never submits raw Markdown. Buttons create semantic action requests or human lifecycle
operations. Uninitialized legacy workspaces show an initialization form for title/objective.

### Archive, Reopen, Restore, Fork, and Trash

- Archive optionally runs a completed agent checkpoint request, takes/deduplicates a verified
  snapshot, then sets `set_aside_at`. Chats/worktree remain. Reopen clears that timestamp only.
- Trash first resolves guarded owned sessions, requires them stopped/explicitly closed, runs the
  existing project `archive_cmd` with abort-on-error, and takes a new snapshot when the current
  digest differs from the latest verified archive.
- Git preflight rejects staged/modified/non-ignored-untracked files. After fetching remote refs,
  HEAD must be reachable from a configured remote ref; otherwise Trash blocks with commit/push
  guidance. There is no UI force override. Once preflight is proven, `git worktree remove --force`
  may discard ignored dependencies/build output, followed by guarded chat tombstoning and
  workspace retirement.
- Restore requires an exact archive, matching repository, available recorded commit, absent target
  memory, and no other live registration. It recreates the worktree, copies/verifies memory,
  re-registers the same ID, then starts setup.
- Fork uses an explicit base (normally fresh `origin/main`), generates a new ID/objective, records
  the source archive relationship operationally, and does not copy the old workspace ledger as
  current authority. Relevant tracked specs/ADRs remain accessible through Git.

### Promotion

`workspace-promote` is a semantic skill: it may synthesize tracked ADRs/docs through normal repo
editing and then checkpoint their paths. The only filesystem promotion service is formal-spec
promotion. It validates all three documents, no open questions, requirement coverage, stable task
IDs, plan readiness, destination confinement/trackability/absence, and relative internal links.
The journal installs the target, replaces map active pointers through the supplied checkpoint, and
removes the v1 `spec/` directory after the map commit point. It never invokes Git publication.

### Migration and compatibility

Migration order is operational registry → chat backfill/tmux tags → CLI/service → memory
initialization → provider adapters → UI actions → archive/removal cutover → old harness cleanup.
Until the Textual cutover task lands, the CLI dispatcher preserves no-argument legacy behavior.
Until all legacy worktrees are initialized, the tree and chat launch remain available with an
explicit uninitialized-memory warning; orientation reports that state rather than fabricating an
objective.

The old branch-name spec hook, `.claude/active-spec`, `specs/.context`, spec sessions, tier routing,
and repeated spec rules are removed only after Claude/Codex walkthroughs prove the new path.
Existing tracked historical specs are not bulk-rewritten; new work uses the new contract and
promotion flow.

## Integration and test seams

### Existing integration points

- `src/depot/worktrees.py`: remote-base creation, porcelain discovery, Git safety/restore.
- `src/depot/daemon/store.py`: additive registry/action/setup/archive/chat migration with busy
  timeout; mirror the existing `PRAGMA table_info` migration tests.
- `src/depot/daemon/launch.py` and `tmux.py`: immutable IDs in environment/options; mirror real-tmux
  tests in `tests/test_daemon_launch.py` and `tests/test_daemon_tmux.py`.
- `src/depot/daemon/app.py`: thin workspace APIs under current Origin/Host middleware and existing
  per-target daemon locks.
- `src/depot/daemon/confine.py`: reuse and extend the tested absolute/dotdot/symlink rejection
  seam.
- `web/src/api.ts`, `usePanes.ts`, `components/PaneGrid.tsx`, and `components/Tree.tsx`: extend the
  existing typed pane/action pattern; mirror `Tree.test.tsx`, `App.test.tsx`, and
  `usePanes.test.ts`.
- `.claude/hooks/spec-session-orient.sh`, `.claude/settings.json`, existing workflow skills,
  `specs/README.md`, and `Makefile work`: migrate from the duplicated context model after the new
  kernel is proven.

### Highest-value automated seams

- Pure codec/validator fixtures for every valid/invalid contract file and reference.
- CLI subprocess tests inside real temporary Git worktrees, covering cwd discovery, stdin/file
  JSON, human/JSON output, and exit status.
- Multiprocess checkpoint races plus injected failure at every journal phase, proving one winner,
  no partial semantic state, and deterministic recovery.
- SQLite migration fixtures built from the current production schema and concurrent daemon/CLI
  writers.
- Bare-origin Git fixtures that prove fetch/fresh-base selection, dependent base, remote
  reachability, restore, dirty/untracked refusal, and ignored-output removal.
- Real tmux tests for environment/options, guarded action injection, exact handoff attachment, and
  reconciliation after database/session interruption.
- Snapshot tests that mutate/corrupt bytes and prove manifest verification, deduplication, index
  rebuild, restore refusal, and archive/checkpoint serialization.
- API/TestClient and React tests for setup persistence, workspace pane, action status/retry,
  Archive/Reopen, and guarded Trash.

### Manual verification

Use a throwaway remote-backed project and real profiles. Observe Claude hook orientation and Codex
seed orientation; create parallel chats; checkpoint; hand off across providers; fail/retry setup;
inspect the workspace pane from desktop and phone; archive/reopen; trash only after push; restore
the exact workspace; fork it from current main. Confirm the native CLIs and their ordinary harness
behavior remain intact throughout.

## Operational considerations

- All global paths are namespaced under the existing `DaemonEnv.state_dir`, including dev/prod
  separation. Inject `DEPOT_ENV` into chats so CLI and daemon never select different databases.
- Install a stable user-level `depot` executable during Depot deployment and inject `DEPOT_CLI` as
  a fallback. Do not assume another project's shell includes Depot's repository virtualenv.
- Archive manifests and operation journals are fsynced and self-describing. Startup and every
  target mutation attempt recovery before accepting new work.
- Workspace/archive indexes can be rebuilt from live maps/manifests. Chat actions/setup runs are
  operational and may be pruned later through an explicit retention policy.
- Keep every archive version initially. Display aggregate size in the UI; introduce pruning only
  after observed use. The 100 MiB capture limit is configurable and independent of the 2 MB text
  preview limit.
- Current `agent_docs/architecture.md`, root README, console entrypoint, and Textual code remain in
  transition. Coordinate final documentation/entrypoint cleanup with agent-dashboard task 11
  rather than adding new TUI features.
- Diagnose the existing `test_pane_state_reports_alive_running_command` failure separately before
  using a green full gate as completion evidence. Do not loosen that assertion in this feature.
- Path handling, shell command configuration, terminal prompt injection, archive/restore, database
  migration, and destructive Trash are review hotspots even where the base harness does not name
  them globally.

## Open questions

None.
