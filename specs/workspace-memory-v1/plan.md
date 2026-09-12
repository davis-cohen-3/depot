---
status: superseded
---

> **Superseded (2026-08-03):** Historical plan only. Its semantic workspace tasks are replaced by
> [`specs/control-plane-v1/README.md`](../control-plane-v1/README.md).

# Depot workspace memory v1 plan

## Execution strategy

Execute one `TASK-###` per autonomous build run and PR, in dependency order. The tasks are
deliberately sequential where they share the workspace service/store/API seams; do not parallelize
them merely because separate files are named. Every run binds to this bundle, reads the referenced
requirements/design sections, uses TDD for new behavior, runs `make check`, exercises the highest
available real behavior, and leaves a checkpoint/handoff for the next run once the workspace
kernel exists.

Before TASK-001, restore a green baseline by separately diagnosing the known
`test_pane_state_reports_alive_running_command` failure or rebase onto the commit that resolves it.
Do not weaken or mark that assertion expected-failing. The workspace feature may preserve the
legacy no-argument Textual entrypoint until agent-dashboard task 11 is approved; it must not add
TUI features or silently perform that deletion.

The migration is expand-first and contract-last: add operational/schema compatibility, prove the
new CLI and native-provider paths, then retire the old archive/context behavior. Messaging/inbox/
conversation work is excluded from every task.

## Tasks

### TASK-001 — Implement the portable contract kernel

**Status:** pending  
**Requirements:** REQ-001, REQ-004, REQ-008  
**Design:** [Workspace application package](./design.md#workspace-application-package),
[Portable filesystem contract](./design.md#portable-filesystem-contract)  
**Depends on:** None

#### Outcome

A framework-independent `depot.workspace` kernel can parse, render, discover, and validate every
settled workspace file using deterministic packaged templates and stable errors.

#### Work

1. Add `errors`, `models`, `paths`, `codec`, `templates`, and `validate` modules with injected
   clock/ID seams and strict UTF-8/frontmatter/heading parsing.
2. Encode the exact map, scoping, formal-spec, checkpoint, decision, and handoff contracts and the
   allowed closed path inventory; reserve no message behavior.
3. Implement containing-worktree discovery, common-Git-directory identity, root confinement,
   safe names, exact record ID resolution, and managed `.workspace/` ignore-marker support.
4. Build valid fixtures and a table of invalid unknown paths, symlinks, duplicate/missing headings,
   malformed metadata, illegal states/statuses/IDs, broken links, and artifact nesting.

#### Done when

- A valid minimal or fully populated workspace round-trips without semantic change.
- Validation reports all structural/referential issues without writing.
- Every settled optional document is materializable from one canonical packaged template.
- No FastAPI, tmux, SQLite, or CLI dependency appears in the kernel modules.

#### Verification

- Run focused codec/path/validation tests, including real temporary Git worktrees and confinement
  attacks.
- Run `make check`.

### TASK-002 — Add the stable operational workspace registry

**Status:** pending  
**Requirements:** REQ-002, REQ-017, REQ-019  
**Design:** [Operational SQLite schema](./design.md#operational-sqlite-schema),
[Operational control plane](./design.md#operational-control-plane)  
**Depends on:** TASK-001

#### Outcome

SQLite can represent stable workspaces, immutable chat ownership, parent/task links, setup runs,
action requests, handoff attachments, and archive indexes without losing current production rows.

#### Work

1. Add the new tables/columns through guarded additive migrations and configure a connection busy
   timeout plus explicit short transactions.
2. Backfill one operational workspace row per existing project/workspace pair, including missing
   chat-only stubs; backfill every existing chat's `workspace_id` before enforcing it in code.
3. Migrate current reversible archive rows into `set_aside_at` while retaining compatibility reads
   and without claiming a verified snapshot exists.
4. Add typed Store methods that enforce one live root per ID, immutable chat association, exact
   action/handoff linkage, and no project/name-only identity decisions in new code.

#### Done when

- A database at every currently supported schema version opens and migrates without data loss.
- Existing chats remain visible and receive stable IDs; new chats cannot change workspace IDs.
- Duplicate live registration and cross-workspace attachment attempts fail deterministically.
- Concurrent daemon/CLI store writers honor busy timeout and transaction boundaries.

#### Verification

- Mirror and extend `tests/test_daemon_store.py` migration fixtures, including a byte-for-byte
  current-schema fixture and concurrent writers.
- Run `make check`.

### TASK-003 — Build cross-process mutation transactions

**Status:** pending  
**Requirements:** REQ-005, REQ-006, REQ-008, REQ-016  
**Design:** [Cross-process transaction contract](./design.md#cross-process-transaction-contract)  
**Depends on:** TASK-001, TASK-002

#### Outcome

Daemon and CLI processes serialize workspace mutations through global locks and recover staged
multi-file operations across crashes without polluting the closed semantic tree.

#### Work

1. Implement root/workspace-keyed `fcntl.flock`, global staging, fsynced journals, atomic replace,
   exclusive immutable creates, and deterministic cleanup.
2. Define the map replacement as commit point and implement before-point rollback, after-point
   roll-forward, hash mismatch conflict preservation, and next-command/startup recovery.
3. Expose fault-injection phases and operation-result metadata for service tests.
4. Serialize archive inventory with semantic mutations and retain the daemon's inner asyncio lock
   only as request-ordering optimization.

#### Done when

- Two real processes cannot both commit a stale map mutation.
- Failure at every journal boundary recovers to exactly the before or after semantic state.
- Staging/locks/journals never appear under `.workspace/`.
- External edits during recovery yield `recovery_conflict` without deleting material.

#### Verification

- Run multiprocess race and phase-fault tests against real files and SQLite.
- Inspect interrupted-operation fixtures on disk, then run `make check`.

### TASK-004 — Ship the CLI dispatcher and bootstrap/read commands

**Status:** pending  
**Requirements:** REQ-001, REQ-003, REQ-004, REQ-008, REQ-009  
**Design:** [CLI contract](./design.md#cli-contract),
[Initialization, discovery, and registration](./design.md#initialization-discovery-and-registration)  
**Depends on:** TASK-001, TASK-002, TASK-003

#### Outcome

An installed `depot workspace` command can initialize/register/orient/validate/materialize/list
workspace memory from any worktree directory with strict human and JSON behavior.

#### Work

1. Add the `argparse` dispatcher and retain legacy no-argument behavior until TUI cutover.
2. Implement shared targeting/authorship/input/output/error adapters and ensure a stable user-level
   executable plus `DEPOT_CLI` fallback exists for managed chats.
3. Implement `init`, `register`, `orient`, `validate`, `document ensure`, and `history list/show`
   through `WorkspaceService`.
4. Add `user_id` migration/default configuration and explicit dev/prod state routing.

#### Done when

- Nested-cwd discovery and `--root` target exactly one worktree and fail closed on mismatch.
- Strict stdin/file JSON rejects unknown fields and outputs the settled human/JSON error contract.
- Init/register are non-overwriting and orientation never guesses a handoff/task.
- The same service methods are ready for daemon route use; the CLI contains no duplicate semantics.

#### Verification

- Run CLI subprocess tests from nested, unregistered, mismatched, malformed, and valid temporary
  worktrees in human and JSON modes.
- Invoke the installed command outside the Depot repository, then run `make check`.

### TASK-005 — Implement checkpoints, decisions, and history writes

**Status:** pending  
**Requirements:** REQ-005, REQ-006, REQ-008  
**Design:** [Documents, artifacts, decisions, and checkpoints](./design.md#documents-artifacts-decisions-and-checkpoints)  
**Depends on:** TASK-003, TASK-004

#### Outcome

Agents can create optimistic checkpoint transactions and immutable accepted decisions through the
public CLI with exact history projections.

#### Work

1. Implement strict checkpoint/decision payload models, inferred chat/human authorship, no-op
   detection, supersession validation, and settled Markdown rendering.
2. Commit checkpoint record/map/recent-record projection through the transaction engine and return
   `workspace_changed` on stale `updated_at`.
3. Append decisions without map churn and extend history list/show for new records.
4. Add semantic fixtures for parallel checkpoint conflict/reconcile and parallel unique decisions.

#### Done when

- Checkpoint current and historical values have one intentional projection relationship and no
  duplicated session context.
- Stale/no-op/invalid commands create no file.
- Decisions are immutable, exact-ID addressable, and safe under parallel creation.

#### Verification

- Run service, CLI, concurrency, and recovery tests; manually inspect generated Markdown.
- Run `make check`.

### TASK-006 — Add artifact capture and guarded spec promotion

**Status:** pending  
**Requirements:** REQ-010, REQ-018  
**Design:** [Archive manifest](./design.md#archive-manifest), [Promotion](./design.md#promotion)  
**Depends on:** TASK-004, TASK-005

#### Outcome

Agents can capture immutable raw evidence and perform the one allowed mechanical authority
transition for a ready formal spec.

#### Work

1. Implement `artifact add` with regular-file/no-symlink checks, safe descriptive naming,
   extension preservation, exclusive atomic copy, configurable 100 MiB limit, and structured
   observed/allowed-size errors.
2. Implement formal spec readiness/reference/destination/ignore validation and checkpoint-paired
   journaled promotion into an absent tracked directory.
3. Prove promotion rollback before the map commit and roll-forward removal after it.
4. Keep artifact capture, text preview limits, semantic conclusion, and Git publication separate.

#### Done when

- Source artifacts are unchanged, destinations never overwrite, and binary data never enters JSON.
- Invalid/draft/open-question specs and ignored/existing/escaping destinations are rejected.
- Successful promotion leaves one tracked authority, no local duplicate, and updated map pointers.

#### Verification

- Run file-type/size/symlink/confinement tests and real-Git promotion/recovery tests.
- Run `make check`.

### TASK-007 — Bind chat launch, handoff, and reconciliation to stable identity

**Status:** pending  
**Requirements:** REQ-002, REQ-003, REQ-007, REQ-013  
**Design:** [Orientation and provider adapters](./design.md#orientation-and-provider-adapters),
[Handoff and human-requested actions](./design.md#handoff-and-human-requested-actions)  
**Depends on:** TASK-002, TASK-004, TASK-005

#### Outcome

New/reconciled tmux chats carry immutable workspace identity, exact handoff attachments, and an
atomic checkpoint-plus-handoff command without yet automating successor actions.

#### Work

1. Extend chat launch/store/tmux tags and reconciliation with chat/workspace IDs and environment
   routing while preserving configured native launch commands.
2. Implement handoff payload/task-reference validation and the paired checkpoint/handoff
   transaction, including optional exact action-request completion.
3. Add exact one-successor attachment storage and make `orient` return only the caller's attached
   handoff.
4. Keep chat close/reopen, native transcript resume, and semantic handoff as separate concepts.

#### Done when

- Database loss/reconciliation recovers workspace association from guarded tmux options.
- Cross-workspace actor/task/handoff attempts fail.
- Handoff failure produces neither checkpoint nor handoff; success returns both exact IDs.
- Orient never selects an unattached history record.

#### Verification

- Extend real-tmux launch/reconcile tests and CLI/service handoff failure/race tests.
- Run a manual source-chat handoff command, then run `make check`.

### TASK-008 — Install the provider-neutral workspace skill kernel

**Status:** pending  
**Requirements:** REQ-003, REQ-007, REQ-018, REQ-019  
**Design:** [Orientation and provider adapters](./design.md#orientation-and-provider-adapters),
[Migration and compatibility](./design.md#migration-and-compatibility)  
**Depends on:** TASK-004, TASK-005, TASK-007

#### Outcome

Claude and Codex invoke the same orient/checkpoint/promote/handoff semantics through their native
harness surfaces, with one canonical skill source and no old context duplication in the active
path.

#### Work

1. Add canonical `workspace-orient`, `workspace-checkpoint`, and `workspace-promote` skills and
   update `handoff` to call the CLI; add only bounded routing clauses to existing workflow skills.
2. Convert Claude's SessionStart hook into a fail-open thin orientation adapter and add profile
   metadata/seed adaptation for Codex and generic future native agents.
3. Package/install the skills into provider-native locations and preserve the existing
   harness-travel manifest/algorithms.
4. Keep old `.context`/active-spec/session behavior present but inactive behind an explicit
   migration fallback until the final walkthrough.

#### Done when

- Claude hook and Codex seed both produce the same compact orientation and priority behavior.
- A chat can call the installed CLI outside Depot's repository virtualenv.
- No provider adapter contains copied schema/template/record logic.
- Existing brainstorm/grill/write-plan/diagnose/verify behavior remains native and focused.

#### Verification

- Run hook/seed/install tests and real Claude/Codex start/resume/manual checkpoint walkthroughs.
- Run `make check`.

### TASK-009 — Create fresh-base workspaces and persist setup lifecycle

**Status:** pending  
**Requirements:** REQ-001, REQ-011, REQ-017, REQ-019  
**Design:** [Fresh-base creation and setup](./design.md#fresh-base-creation-and-setup)  
**Depends on:** TASK-002, TASK-004

#### Outcome

Workspace creation fetches and uses an exact remote base, initializes semantic memory and
parent/task identity, and exposes durable setup status/logs with retry/open-anyway behavior.

#### Work

1. Replace implicit canonical-HEAD worktree creation with porcelain discovery, fetch/prune,
   exact `origin/main` resolution, and explicit committed dependency-base support.
2. Expand API creation input with title/objective, parent/task, base, and setup override; journal
   worktree registration plus semantic initialization and clean up failed Git creation safely.
3. Persist setup runs/logs and authoritative state, retain streamed deltas, and add retry,
   edited-command retry, and explicit open-anyway application operations.
4. Back the tests with a real bare origin and distinct stale local-main/remote-main commits.

#### Done when

- Default creation always lands at the fetched remote-main commit; fetch/base failure creates no
  misleading workspace.
- Parent/task linkage is validated without copying the parent spec or status.
- Setup failure preserves the worktree/memory, survives daemon restart, and can be retried.
- Chat launch is gated until setup success or explicit open-anyway.

#### Verification

- Run bare-origin worktree/API/setup persistence/restart tests and a real setup-fail/retry cycle.
- Run `make check`.

### TASK-010 — Add the read-only workspace pane and projections

**Status:** pending  
**Requirements:** REQ-004, REQ-012, REQ-014, REQ-017  
**Design:** [Workspace pane](./design.md#workspace-pane)  
**Depends on:** TASK-004, TASK-005, TASK-006, TASK-009

#### Outcome

Desktop and phone can open a typed workspace pane showing the current map, relevant resources,
validation, relationships, setup, and archive summaries without editing raw Markdown.

#### Work

1. Add focused read-model API routes and extend tree types with workspace identity/memory/setup/
   parent/archive projection fields.
2. Add the `workspace` pane kind, `WorkspacePane`, tree affordance, active/history link handling,
   validation rendering, and uninitialized-memory form.
3. Reuse the existing confined Markdown/file endpoint for linked content and preserve desktop
   grid/mobile single-pane navigation.
4. Render action affordances from server-provided allowed actions without implementing their
   orchestration in the component.

#### Done when

- The pane refreshes from semantic/operational authority and never becomes an editor/cache.
- Missing/invalid/uninitialized/archived states have explicit usable presentations.
- Active documents and exact records open safely in existing viewer panes.
- Phone navigation reaches the same information and actions without a desktop-only dependency.

#### Verification

- Extend API, Tree, App, pane-hook, and component tests; inspect desktop and mobile responsive views.
- Run `make check`.

### TASK-011 — Orchestrate checkpoint, close, and handoff/continue actions

**Status:** pending  
**Requirements:** REQ-007, REQ-013  
**Design:** [Handoff and human-requested actions](./design.md#handoff-and-human-requested-actions)  
**Depends on:** TASK-007, TASK-008, TASK-010

#### Outcome

Human-triggered semantic actions queue safely into a selected ready native chat and drive closure
or exact cross-provider continuation only after the agent-authored command succeeds.

#### Work

1. Add action create/read/cancel/retry APIs and UI state for checkpoint, checkpoint-and-close, and
   handoff-and-continue with source chat and successor profile selection.
2. Extend the monitor to inject the canonical literal action prompt once at `needs-input`, without
   interrupting working chats or creating a general message scheduler.
3. Add an action runner that observes committed record IDs, performs guarded close or exact
   successor launch/attachment, publishes pane-open events, and preserves predecessors.
4. Implement visible queued/injected/completed/failed/cancelled states and explicit
   close/archive-without-checkpoint escape paths.

#### Done when

- No semantic action is fabricated from terminal output or delivered while a chat is working.
- Repeated polling/restart cannot inject or launch twice.
- A successful handoff can continue Claude→Codex, Codex→Claude, or same-provider while ordinary
  adjacent chats remain unaffected.
- Failed agent/CLI/successor launch stages are inspectable and explicitly retryable.

#### Verification

- Run monitor/action idempotency/race/guarded-tmux tests and App orchestration tests.
- Complete a real checkpoint-and-close and handoff-and-continue flow, then run `make check`.

### TASK-012 — Create verified Archive snapshots and Reopen behavior

**Status:** pending  
**Requirements:** REQ-014, REQ-016  
**Design:** [Archive manifest](./design.md#archive-manifest),
[Archive, Reopen, Restore, Fork, and Trash](./design.md#archive-reopen-restore-fork-and-trash)  
**Depends on:** TASK-003, TASK-005, TASK-010, TASK-011

#### Outcome

Archive/Reopen retains its familiar reversible workspace UX while every Archive is backed by a
deduplicated, verified, independently indexable memory snapshot.

#### Work

1. Implement temp-directory snapshot copy, inventory, checksums, content digest, manifest fsync/
   rename, index write, and manifest-driven index rebuild under the workspace lock.
2. Enhance Archive to optionally wait for a checkpoint action, deduplicate unchanged memory, then
   set aside; implement Reopen as state-only reversal.
3. Add snapshot list/detail/validation UI/API projections and archive-without-checkpoint flow.
4. Migrate legacy set-aside rows without claiming or manufacturing snapshots.

#### Done when

- Corrupt/partial snapshots never appear valid or set the workspace aside.
- Identical repeated archives reuse the verified snapshot; changed memory versions it.
- Deleting/rebuilding SQLite archive indexes from manifests preserves browse results.
- Reopen cannot alter snapshot or workspace-memory bytes.

#### Verification

- Run corruption/failure/dedup/index-rebuild/concurrent-checkpoint tests and Archive/Reopen UI tests.
- Inspect a real snapshot/manifest and run `make check`.

### TASK-013 — Restore and fork archived workspaces

**Status:** pending  
**Requirements:** REQ-015, REQ-017  
**Design:** [Archive, Reopen, Restore, Fork, and Trash](./design.md#archive-reopen-restore-fork-and-trash)  
**Depends on:** TASK-009, TASK-012

#### Outcome

An exact archive can resume the same workspace identity at its recorded code state, while an
intentional current-main fork creates a clearly related new workspace.

#### Work

1. Implement exact archive selection/verification, repository/commit availability checks,
   one-live-ID enforcement, worktree recreation, semantic copy/registration, and setup rerun.
2. Implement fork creation with explicit base, new ID/title/objective, source archive relationship,
   and no implicit ledger copy.
3. Add human API/UI flows showing recorded branch/commit, target, setup state, and actionable
   failure when Git state is missing.
4. Cover older-snapshot selection, duplicate-live restore, destination collision, corrupt archive,
   and unavailable-commit cases.

#### Done when

- Restore preserves ID/history bytes and never substitutes another base.
- Fork has a new ID and explicit provenance while using a freshly resolved base.
- Neither path overwrites an existing worktree or semantic root.
- Restored/forked setup behavior matches ordinary creation.

#### Verification

- Run bare-origin archive/restore/fork/API/UI tests and real restore/fork walkthroughs.
- Run `make check`.

### TASK-014 — Replace unsafe Trash with preservation and Git preflight

**Status:** pending  
**Requirements:** REQ-014, REQ-016, REQ-019  
**Design:** [Archive, Reopen, Restore, Fork, and Trash](./design.md#archive-reopen-restore-fork-and-trash),
[Migration and compatibility](./design.md#migration-and-compatibility)  
**Depends on:** TASK-009, TASK-012, TASK-013

#### Outcome

Trash cannot remove a worktree until memory is current, sessions are guarded, hooks succeed, and
Git proves source recovery; the old unconditional force path is no longer reachable.

#### Work

1. Implement memory-digest/snapshot requirement, chat/dev guarded-stop requirement, archive-hook
   abort behavior, clean/staged/non-ignored-untracked checks, fetch, and remote-HEAD reachability.
2. After the complete preflight only, use Git removal to discard remaining ignored outputs, then
   guarded-kill/tombstone chats and retire registration in fail-safe order.
3. Replace current archive/unarchive/trash route/UI semantics and remove writes to the old archive
   table after compatibility migration.
4. Return structured blockers/remediation for dirty files, active sessions, failed hook/fetch,
   unpushed commits, stale snapshot, and Git removal failure; expose no destructive override.

#### Done when

- Every failed preflight leaves worktree, memory, chats, and registration recoverable.
- A clean pushed workspace with only ignored dependencies can be removed and restored.
- Dirty/untracked/unreachable-commit and TOCTOU session races cannot reach force removal.
- Legacy archive rows and current API clients migrate without ambiguous behavior.

#### Verification

- Extend the tuned destructive-trash tests with bare remote, ignored output, hook failure,
  session race, stale snapshot, and restoration after successful trash.
- Run a security review of the full ordered path and `make check`.

### TASK-015 — Cut over the harness and prove the daily workflow

**Status:** pending  
**Requirements:** REQ-003, REQ-012, REQ-019, REQ-020  
**Design:** [Migration and compatibility](./design.md#migration-and-compatibility),
[Manual verification](./design.md#manual-verification),
[Operational considerations](./design.md#operational-considerations)  
**Depends on:** TASK-001 through TASK-014

#### Outcome

The new workspace model is the documented active harness path, all overlapping old context
mechanisms are retired, and real Claude/Codex/desktop/phone/archive workflows are evidenced.

#### Work

1. Run the complete migration on representative existing workspaces and initialize selected legacy
   roots without fabricating objectives.
2. Execute and record the real native-provider/lifecycle walkthrough from the design, including
   parallel chats, cross-provider continuation, setup retry, phone workspace inspection,
   Archive/Reopen, safe Trash, Restore, and Fork.
3. Remove old active-spec/branch-guess/context/session routing and update FLOOR/rules/skills,
   `specs/README.md`, Makefile binding, root README, architecture, glossary, config example, and
   operational docs to the new single contract.
4. Coordinate console/TUI documentation with agent-dashboard task 11; do not delete the TUI
   without its separate explicit approval.
5. Review every requirement and task, run the full gate, inspect the final diff, and write the
   verification report.

#### Done when

- The old and new orientation/context paths cannot both fire.
- A fresh worktree receives the native-provider harness and is immediately workspace-aware.
- Every REQ acceptance item has automated or recorded manual evidence.
- `make check` is green and the real walkthrough has no unreported gap.

#### Verification

- Run `make check` plus the documented real-project desktop/phone/Claude/Codex walkthrough.
- Run `rg` for retired `.context`, `.handoffs`, `.sessions`, `active-spec`, and old orientation
  instructions and justify every remaining historical/template occurrence.
- Review the implementation diff against requirements, design, plan, and ADR 0001.

## Open questions

None.
