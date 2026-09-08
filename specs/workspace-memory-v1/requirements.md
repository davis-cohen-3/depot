> **Superseded (2026-08-03):** These workspace-memory requirements belong to the rejected Agent OS
> boundary. They are retained as historical design provenance. The active replacement is
> [`specs/control-plane-v1/README.md`](../control-plane-v1/README.md), which treats `.workspace/`
> as optional harness-owned Markdown and gives Depot no semantic memory write path.

# Depot workspace memory v1 requirements

## Problem

Depot can create Git worktrees, launch persistent native-agent terminals, and render several panes,
but a workspace has no durable provider-neutral memory. Context currently depends on individual
chat transcripts and a Claude-oriented harness that duplicates task binding, scratch context,
planning history, and session handoffs across several paths. New chats therefore require manual
re-orientation, parallel chats cannot share a trustworthy current coordinate, and destructive
worktree removal does not preserve a complete semantic work record.

Depot needs a lightweight workspace resource that survives chats and providers without replacing
Claude Code, Codex CLI, Gemini, or future native harnesses. It must make the daily workspace easier
to navigate from desktop and phone while placing as little bookkeeping burden as possible on the
coding agents doing the real work.

## Actors and use cases

- **Developer:** creates a fresh worktree workspace, supplies its objective, opens several native
  chats, inspects workspace state and documents, requests checkpoints or continuation, sets work
  aside, restores past work, and safely removes completed worktrees.
- **Native coding-agent chat:** starts inside one immutable workspace identity, progressively
  orients to the relevant task or handoff, works with its normal provider harness, and invokes
  semantic workspace commands when a durable boundary is reached.
- **Depot daemon and web shell:** own operational identity, tmux sessions, setup state, action
  requests, archive indexes, worktree lifecycle, and read-only visual projections of workspace
  memory.
- **Harness maintainer:** installs the same workspace semantics for Claude Code, Codex, Gemini,
  and later providers without maintaining separate schemas or templates.

Primary use cases are discussion-only work, production diagnosis that may become a small fix,
planned enhancements with or without formal specifications, and parent/child workspaces for a
larger initiative.

## Goals

- Make one Git worktree equal one durable, provider-neutral Depot workspace.
- Let many sequential or concurrent native chats share a concise current coordinate without
  loading the complete workspace ledger.
- Preserve accepted decisions, material progress, exact continuation state, and raw evidence in
  one untracked and human-readable workspace contract.
- Give agents deterministic commands for structure, validation, IDs, timestamps, concurrency,
  archiving, and promotion while leaving semantic work to existing workflow skills.
- Make workspace memory easy to inspect and act on from Depot's desktop and phone interfaces.
- Create worktrees from a known remote base, expose setup failures, and prevent memory or source
  loss during archive, restore, and removal.
- Replace the current harness's overlapping `.context`, `.handoffs`, `.sessions`, active-spec,
  tier-routing, and provider-specific orientation mechanisms with one progressive-disclosure
  model.

## Non-goals

- Chat-to-chat messages, inbox delivery, autonomous agent conversations, or conversation records.
- A Depot-owned provider SDK, normalized transcript, permission engine, or replacement agent
  runtime.
- Continuous transcript scraping, a permanent steward agent, automatic semantic checkpoints, or
  loading all workspace files into every chat.
- A browser-based Markdown editor or multi-user collaborative document editing.
- Promoting the complete workspace tree, directly copying decision records into ADRs, or
  automatically committing, pushing, opening PRs, or posting external comments.
- A generic workspace file/record writer, automatic repair, or arbitrary filesystem extensions.
- Automatically copying ignored repository files into new worktrees; setup scripts remain the v1
  environment-preparation mechanism.
- Post-launch search/curation/synthesis skills beyond the initial workspace skill kernel.

## Constraints

- The closed `.workspace/` filesystem schema and its settled Markdown contracts are fixed inputs
  to this implementation; unknown paths are invalid.
- `.workspace/` is untracked operational memory. Tracked source, tests, promoted specifications,
  project documentation, and ADRs remain repository authority.
- SQLite contains rebuildable Depot operational state, not the authoritative semantic workspace
  record. Live agent processes remain native CLIs inside Depot's isolated tmux server.
- The implementation must use the existing Python 3.12, FastAPI, stdlib `sqlite3`, tmux, and
  React/Vite architecture. A new CLI library or ORM is not justified.
- Mutations may originate in either the daemon or a `depot workspace` subprocess and therefore
  require cross-process serialization, not only the daemon's current `asyncio.Lock`.
- Existing Depot databases, worktrees, chats, reversible archive flags, and the temporary Textual
  entrypoint must migrate additively without destroying live sessions.
- Origin/Host protection, path confinement, guarded tmux ownership, and the repository's
  `make check` quality gate remain mandatory.
- The known pre-existing tmux pane-command test failure is a separate baseline defect. It must be
  diagnosed before final feature verification and must not be hidden or weakened by this work.

## Requirements

### REQ-001 — Establish portable workspace identity and memory

**Requirement:** Depot shall initialize one closed `.workspace/` memory root per managed Git
worktree, identified by an opaque stable `workspace_id` shared with operational registration.

**Acceptance:**

- Workspace creation requires a nonempty title and objective and creates only
  the v1 `workspace.md` manifest initially.
- `workspace.md` uses the settled identity/lifecycle frontmatter and fixed orientation sections.
- Optional scoping/spec/history/artifact paths appear only through their bounded workflow.
- `.workspace/` is excluded from Git without requiring every project to commit a `.gitignore`
  change.
- Re-running initialization never overwrites existing memory.

### REQ-002 — Bind chats immutably to workspaces

**Requirement:** Every Depot chat shall reference exactly one stable workspace identity for its
entire lifetime.

**Acceptance:**

- New chat rows store `workspace_id`; tmux receives `DEPOT_WORKSPACE_ID`, `DEPOT_CHAT_ID`, and an
  ownership tag for reconciliation.
- The workspace CLI verifies that the calling chat belongs to the targeted worktree before a
  mutation.
- Provider/model/profile remain chat metadata rather than participant or workspace identity.
- A chat cannot be moved to a different workspace; continuation elsewhere creates another chat.

### REQ-003 — Orient new chats progressively

**Requirement:** A provider-neutral orientation capability shall establish the current workspace
coordinate without guessing assignments or loading the full ledger.

**Acceptance:**

- `depot workspace orient` validates and returns identity, objective, lifecycle state, current
  position, next milestone, blockers, active-document paths, and any explicitly attached handoff.
- Orientation never selects the newest handoff or an unclaimed plan task implicitly.
- A launch task takes priority, followed by an explicitly attached handoff; with neither, the
  agent gives a short readiness summary and waits.
- Orientation is read-only and works from a nested worktree directory or outside a Depot chat.
- Claude and Codex use native supported startup/seed seams while invoking the same semantic skill
  and command; future providers require only thin adapters.

### REQ-004 — Materialize and inspect bounded workspace resources

**Requirement:** Agents shall be able to create allowed optional documents and inspect durable
history without constructing schema paths or scanning timestamped filenames.

**Acceptance:**

- `document ensure` supports exactly the three settled scoping and three settled formal-spec
  document kinds, is idempotent, and never rewrites existing content.
- `history list/show` supports checkpoint, decision, and handoff records, exact same-workspace ID
  resolution, type/limit filtering, and human or JSON output.
- No message/inbox history command is present.
- Creating or reading a document does not implicitly update `workspace.md`.

### REQ-005 — Checkpoint material workspace progress safely

**Requirement:** A checkpoint shall be one explicit semantic operation that appends durable
progress and updates the current workspace projection without losing a concurrent chat's work.

**Acceptance:**

- Input includes the observed `updated_at`, nonempty material progress, and optional resulting
  map values; omitted values carry forward.
- A stale caller receives `workspace_changed` and no partial write.
- A semantic no-op creates neither a record nor a map update.
- Success creates one immutable checkpoint, atomically replaces the map projection, and returns
  the new timestamp and record path.
- Injected failures between staged writes are recoverable and do not leave a half-committed
  semantic operation.

### REQ-006 — Preserve accepted decisions without duplicating the map

**Requirement:** Accepted workspace choices shall be recorded as immutable decision records while
proposals and current workspace state remain in their own authorities.

**Acceptance:**

- `decision` records context, the accepted choice, rationale, alternatives, consequences,
  supersession, and related links using generated identity/time/authorship.
- Superseded IDs must resolve to decisions in the same workspace.
- Decision creation is append-only, parallel-safe, and does not rewrite `workspace.md`.
- Project ADRs are synthesized through the promotion skill rather than copied one-to-one.

### REQ-007 — Continue work through an exact handoff

**Requirement:** Depot shall transfer unfinished work from one chat to one explicitly created
successor through a checkpoint-paired handoff.

**Acceptance:**

- `handoff` requires a source chat and atomically creates the checkpoint plus immutable
  continuation record.
- The handoff carries a plain assignment or validated `TASK-###`, exact resume point,
  session-only context, and relevant pointers without restating workspace state.
- Successor creation is a separate Depot action that attaches this exact handoff, preserves the
  predecessor, launches the selected native profile, and opens the returned terminal.
- Launch failure leaves the completed handoff available for an explicit retry.
- Handoff and orientation never infer a continuation from history.

### REQ-008 — Validate and fail predictably

**Requirement:** The workspace CLI and service shall fail closed with deterministic diagnostics
and no implicit repair.

**Acceptance:**

- `validate` checks the settled schema, map, document shapes, filenames, references, artifact
  constraints, worktree identity, and registration consistency without modifying files.
- Human errors are concise and path-specific; JSON errors contain a stable symbolic code and
  message; failed commands exit nonzero.
- Unknown JSON fields, arbitrary paths/kinds, identity mismatches, and invalid references are
  rejected before mutation.
- A valid but unregistered memory root can be diagnosed and explicitly registered without being
  rewritten.

### REQ-009 — Provide one semantic workspace CLI

**Requirement:** Native agents and terminal users shall use a provider-neutral `depot workspace`
CLI backed by the same application service as the web daemon.

**Acceptance:**

- The initial public commands are `init`, `register`, `orient`, `checkpoint`, `decision`,
  `handoff`, `document ensure`, `artifact add`, `history list/show`, `validate`, `spec promote`,
  `archive`, and `restore`.
- Default targeting discovers the containing Git worktree; `--root` is the explicit override;
  neither path silently chooses a globally active workspace.
- Semantic mutations accept strict command-specific JSON through stdin or a named input file;
  human-readable output is default and `--json` is stable machine output.
- The `depot` executable is callable from managed native-agent sessions in both development and
  production installations.

### REQ-010 — Capture immutable evidence safely

**Requirement:** Agents shall be able to preserve raw evidence without putting large or binary
content into command JSON or inventing artifact names.

**Acceptance:**

- `artifact add` copies an existing regular non-symlink source file atomically into the flat
  artifact directory, preserving its extension and leaving the source unchanged.
- Depot generates the timestamped descriptive filename and never overwrites an artifact.
- Capture defaults to a configurable 100 MiB per-file ceiling, has no initial aggregate cap, and
  returns `artifact_too_large` with observed/allowed sizes when rejected.
- The existing 2 MB text-viewer limit remains a separate rendering policy.

### REQ-011 — Create fresh-base worktrees with durable setup state

**Requirement:** Ordinary workspaces shall start from an explicitly resolved remote base and
shall expose setup as a persistent, recoverable operational lifecycle.

**Acceptance:**

- Depot fetches `origin` and defaults to the exact resolved `origin/main` commit; it does not use
  a stale canonical-checkout `HEAD` or silently fall back when remote resolution fails.
- A dependent workspace may explicitly select a committed branch/commit base and records that
  dependency operationally.
- Creation accepts title, objective, optional parent/task link, and optional setup override.
- Setup runs from the worktree root, persists running/succeeded/failed/open-anyway state and logs,
  streams live deltas, and supports retry or edited-command retry.
- Setup failure preserves the worktree and memory and does not change semantic workspace state.

### REQ-012 — Present workspace memory visually

**Requirement:** Depot shall expose workspace memory as a read-only, actionable pane usable on
desktop and phone.

**Acceptance:**

- The pane renders the map, active documents, recent history, validation findings,
  parent/child links, and archive snapshots.
- Linked documents open through the existing Markdown pane.
- Semantic checkpoint, handoff/continue, archive, reopen, and guarded-trash actions are visible
  only when valid for the workspace/chat state.
- No generic browser Markdown editor is added.

### REQ-013 — Orchestrate human-requested semantic chat actions

**Requirement:** Depot shall coordinate checkpoint, checkpoint-and-close, and
handoff-and-continue requests without scraping a transcript or pretending the daemon can author
semantic content.

**Acceptance:**

- The developer selects a source chat; Depot queues an operational action and injects the
  canonical skill request only when the native chat is ready for input.
- The invoked CLI validates and completes the exact action request with generated record IDs.
- Depot closes a source chat or launches/attaches a successor only after the semantic command
  succeeds.
- Pending/failed actions are visible, cancellable, and retryable; close-without-checkpoint and
  archive-without-checkpoint remain explicit escape paths.

### REQ-014 — Archive and reopen live workspaces with verified snapshots

**Requirement:** Archiving shall preserve an immutable verified memory snapshot while retaining
Depot's reversible set-aside workspace experience.

**Acceptance:**

- Archive copies the complete `.workspace/` into versioned global storage, writes a self-describing
  manifest/inventory/checksums, verifies it, and only then marks the live workspace set aside.
- Repeating Archive with unchanged memory creates no duplicate snapshot; changed memory produces
  another immutable version.
- Reopen clears only set-aside state and retains all snapshots.
- Archive validation findings are stored but do not prevent preservation.
- Snapshot indexes can be rebuilt from manifests without SQLite being semantic authority.

### REQ-015 — Restore or fork exact archived work

**Requirement:** A deleted workspace shall be recoverable from an explicit verified archive
without conflating continuation with a new code lineage.

**Acceptance:**

- Restore selects an exact snapshot, verifies it, recreates the recorded committed Git state,
  preserves `workspace_id`, restores memory, reruns setup, and permits only one live registration.
- Missing recorded Git state fails explicitly rather than substituting current main.
- Fork creates a new workspace ID from an explicit current-main or other base while recording the
  source workspace/archive relationship.
- Neither operation overwrites existing workspace memory.

### REQ-016 — Prevent destructive source or memory loss

**Requirement:** Trash shall remove a worktree only after both semantic memory and source-code
recovery are proven.

**Acceptance:**

- Trash creates a fresh verified snapshot when the latest one does not cover current memory.
- Live chats/dev servers are stopped or explicitly closed through guarded tmux ownership checks.
- Modified, staged, non-ignored untracked, and unrecoverable local commit state blocks removal
  with exact remediation guidance.
- After preflight passes, removal may discard ignored build/dependency output but never bypasses
  the source checks.
- The initial UI exposes no destructive override for dirty or unpushed work.

### REQ-017 — Represent parent and child workspaces without task duplication

**Requirement:** Depot shall model multi-worktree initiatives while preserving the parent's
formal plan as the sole task/status authority.

**Acceptance:**

- Operational registration and archive manifests may store `parent_workspace_id` and optional
  `parent_task_id`.
- A child receives its own objective and checkpoint history and points to the parent's promoted
  specification/task rather than copying it.
- A child does not update the parent plan; the parent records reviewed child completion.
- A child creates a formal spec only for an independently substantial work item.

### REQ-018 — Promote only curated project authority

**Requirement:** Workspace promotion shall synthesize durable project documentation and shall
mechanically move only an implementation-ready formal spec bundle.

**Acceptance:**

- `workspace-promote` selects and synthesizes durable ADRs/project documentation using repository
  conventions; workspace decisions remain provenance.
- `spec promote` requires valid requirements/design/plan with no readiness questions and a plan
  status at least `ready`.
- The target is repository-relative, outside `.workspace/`, trackable, and absent; promotion
  never merges or overwrites.
- Promotion installs the tracked bundle, removes the local duplicate, updates pointers through a
  checkpoint, and never stages/commits/pushes.

### REQ-019 — Migrate the existing harness and operational state safely

**Requirement:** Existing Depot worktrees, chats, archive flags, and harness behavior shall
transition without losing live sessions or requiring a big-bang rewrite.

**Acceptance:**

- SQLite migration is additive, uses an explicit busy timeout, and backfills stable operational
  workspace rows for existing project/workspace pairs before attaching chats.
- Existing worktrees without semantic memory remain visible as uninitialized and can be initialized
  with human-supplied title/objective.
- Existing set-aside state maps to the enhanced Archive/Reopen behavior without pretending an old
  flag already has a verified snapshot.
- The old active-spec, `.context`, `.sessions`, and branch-guessing orientation paths are removed
  only after the new orientation path and migration are proven.
- The initial skill kernel consists of `workspace-orient`, `workspace-checkpoint`,
  `workspace-promote`, and the updated `handoff`, with bounded routing changes to existing skills.

### REQ-020 — Prove the real native-agent and lifecycle experience

**Requirement:** Completion shall be demonstrated through the repository gate and real end-to-end
behavior, not only unit compilation.

**Acceptance:**

- Unit/integration tests cover schema validation, CLI subprocess behavior, SQLite migrations,
  cross-process concurrency, crash recovery, path confinement, exact handoff attachment, archive
  verification, restore/fork, and safe-removal preflight.
- Frontend tests cover creation/setup, workspace-pane projections/actions, archive/reopen,
  checkpoint/close, handoff/continue, and error/retry states.
- A real walkthrough proves Claude and Codex orientation, sequential continuation, parallel chats
  in one workspace, phone inspection, setup failure/retry, archive/reopen, restore/fork, and safe
  trash on a throwaway remote-backed project.
- `make check` passes and the implementation is reviewed against this requirements/design/plan
  bundle.

## Open questions

None.
