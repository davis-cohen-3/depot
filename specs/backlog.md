# Backlog — parked product commitments

Commitments Depot intends to keep but that have no active spec yet. Each entry is a seed for
a future `brainstorm → grill-me → write-plan` pass, not a design. The historical Textual-era
write-ups these came from (`docs/roadmap/`, removed 2026-07-22) live in git history.

## Where things stand, and what is next (2026-09-08)

A snapshot taken after the first two steps of the [desktop flow](./desktop-flow/README.md)
epic. Every item is a merged fact, an active spec, or a seed further down this file; reorder
freely.

**Done today.** desktop-flow 01 (the stage belongs to the selected worktree) merged as #35 and
deployed to prod. desktop-flow 02 (worktree lifecycle: staleness, stale grouping, guarded bulk
trash, active-work stage) spec merged as #36, `status: ready`, one build run.

**Backend status.** The [2026-09-08 audit](./backend-audit-2026-09-08.md) found the backend
meets its user-facing requirements R1–R9 and that prod is healthy. Its four daily-use defects
D1–D4 are fixed and merged (#30, #32); D11 went with the shell rebuild. Still open from that
audit: **D6 only** — the *backend residuals* seed below. D5, D8, D9 and D10 are fixed (#39,
#40); D7 was closed won't-fix after a brainstorm found its common case already correct. Deliberately absent, not
missing: any pane reading, so there is no "which agent needs me" signal
(`desktop-flow/thoughts.md` 5).

**Suggested order.**
1. Build desktop-flow 02 — [`02-worktree-lifecycle.md`](./desktop-flow/02-worktree-lifecycle.md),
   four checkpoints in one run.
2. Live with 01+02, then decide the *deferred navigation chrome* seed: its own spec, or drop it.
3. D5 from the *backend residuals* seed — the one that breaks "phone and desktop see the same
   thing", and small.
4. The *PR create/status* investigation below — the largest orphaned commitment, and the audit
   suspects other cutover casualties beside it.
5. Hygiene: the *spec status drift* seed, and removing the merged desktop-flow worktrees and
   branches.

- **Unify the two conflict-detail discriminators.** Depot's 409 bodies use two different keys for
  the same idea: trash and project-add discriminate on `code`, dev-app start on `reason`
  (`src/depot/daemon/app.py`, models `TrashConflictBody` / `ProjectConflictBody` /
  `DevAppConflictBody`). [typed-conflict-details](./typed-conflict-details.md) brought both under
  the generated contract but deliberately preserved the split — collapsing it changes the wire
  format and every UI branch that reads it. Two known consumer-side oddities to sweep up with it:
  `web/src/api.ts`'s generic `conflictError` still handles the `reason` family even though no
  route reaching it can emit one (`startDevApp` bypasses `post()`), and `confirmation_required`
  has no UI branch because `trashWorktree` always sends `confirmed: true`.

- **Harness config surface in the cockpit.** View and edit the *config surface* of the Claude
  Code harness from a selected workspace — global `~/.claude` (settings, rules, MCP) and
  per-worktree entries (`CLAUDE.md`, `.claude/settings.json`, rules, `make/gate.mk` knobs) —
  plus spec binding (a `.claude/active-spec` picker). Harness *source* (hooks, skills, FLOOR)
  stays view-only. The old TUI design is dead; re-design for the web cockpit.

- **Scope grouping for projects.** Optional `scope:` on registry projects (with top-level
  `scopes:` metadata) so the cockpit can group the project → workspace tree under scopes —
  "workspaces across scopes". Hub-independent. The Life OS ledger/spoke integration that once
  surrounded this idea was speculation and is dropped, not parked.

- **PR create/status was orphaned by the control-plane cutover — decide its fate.** Observed
  2026-08-09 at `39e97c7`: nothing in `src/` or `web/src/` imports `pr_status.py` any more. The
  80-line module and its six tests in `tests/test_pr.py` still pass the gate, so `make check` stays
  green while the feature is wired to nothing — the daemon has no `/api/.../pr` route and the
  cockpit has no PR badge. [Spec 07](./agent-dashboard/07-worktree-pr-parity.md) committed to PR
  create + status, so this reads as an accidental drop rather than a decision — same class as
  `50934c3 fix: restore setup/archive lifecycle hooks the cutover dropped`. **Investigate before
  choosing:** the setup/archive precedent means PR is plausibly not the only casualty, so the first
  step is diffing `main`'s wired surface against the cutover's, not picking restore-vs-delete.
  Worth considering alongside it: a gate check for unreferenced production modules, which would
  have caught this automatically.

- **Backend residuals from the [2026-09-08 audit](./backend-audit-2026-09-08.md).** Verified
  still present on `main` at `cc330cd`:
  - **D5 — two app instances, two event buses. FIXED.** `create_app` built its own `EventBus`
    and lock dicts, and `__main__` served the loopback (33768) and gateway (33767) apps from two
    import-string factories under one `asyncio.gather`, so uvicorn called each factory itself. A
    launch or trash made from the phone never pushed `tree_changed` to a desktop tab, and the
    trash-vs-dev-start exclusion held only within a listener. Now a `SharedState` (bus + both
    lock sets) is built once by `build_pair` and handed to both factories, which `_run_pair`
    serves as instances. The audit's third clause — "Both also run `reconcile`" — was missed by
    that first pass and fixed after: `SharedState.claim_boot()` gives the whole lifespan body to
    whichever listener starts first. Note the bug only ever reproduced under `prod` with
    `DEPOT_TS_OWNER_LOGIN` set — every other path takes `_run_single` and serves one app.
  - **D6 — create blocks on `setup_cmd`. APPROACH CHOSEN, not yet specced.** See
    [`setup-as-a-session.md`](./setup-as-a-session.md) (`status: ready`): setup runs as a tagged
    tmux session on the dev-app pattern (tagged, no store row), create returns once
    `git worktree add` succeeds. The brainstorm found the audit's harm mis-stated — the work
    survives a client disconnect, so this is observability, not corruption. Grilled to a settled
    shape on 2026-09-09; every open question is closed and the file carries a **Resolved shape**
    section. Next step is `write-plan`, not a build run. Resurfaced by desktop-flow 01's late-create edge (`desktop-flow/thoughts.md` 36).
  - **D7 — reconcile is boot-only. CLOSED, won't fix (2026-09-09, Davis).** The audit's framing
    made this sound broader than it is. Three cases hide inside "ended outside Depot", and only
    one is D7:
    - *An agent exits on its own* — the common case, and already correct. `ensure_server` sets
      `remain-on-exit on` server-wide, so the session survives with a dead pane, and `build_tree`
      derives `exited` from `tmux.pane_states` on every request rather than from the store.
      Nothing is stale.
    - *The tmux server dies, or the box reboots* — the daemon goes with it and launchd restarts
      it, so boot reconcile is exactly the right trigger. Already self-healing.
    - *`tmux kill-session` while both the server and daemon keep running* — the only real D7. The
      row renders as `missing` with `live=False`, which is honest rather than wrong: a session
      Depot knows of and cannot see. The cost is one manual close, occasionally.
    Rejected on cost: periodic reconcile is not a read. It adopts unknown tagged sessions (with
    empty `project`/`worktree`) and reopens renamed ones, so polling it turns a boot-time
    write path into a recurring one to remove a row the user can close in a click.
    **The load-bearing assumption is `remain-on-exit on`.** If that is ever turned off, the first
    case collapses into the third — agents exiting would leave stale rows on every run — and this
    decision must be revisited, not inherited.
  - **D9 — foreign checkouts adopted. FIXED.** `_status` now refuses a directory whose git
    common dir is not the project's, covering `discover` and `status_of` at once. Davis's call:
    skip silently — a foreign directory is simply not a worktree. Note two tests had built their
    fixtures out of the defect (a bare `git init` standing in for a worktree) and were repaired
    at the setup, not the assertion.
  - **D10 — fresh-worktree gate failure. FIXED.** `contract-sync.sh` now checks for the
    generators it invokes and names `make setup` instead of dying on an internal path.
  - Note for whoever touches `/api/tree` next: desktop-flow 02 adds one git subprocess per
    worktree (`touched_at`) on top of D4's one-call-per-worktree fix — fine at ~27 worktrees.

- **Deferred navigation chrome** (`desktop-flow/thoughts.md` 29): the ⌘K palette, keyboard
  traversal of the rail, a rail filter, collapsible projects. Parked until desktop-flow 01+02 have
  been lived with: a palette over a pruned, readable rail of ~5 rows may be ceremony. Revisit as
  its own spec only if moving around still feels slow.

- **Spec status drift (audit D8 class). DONE — one residual.** The frontmatter is corrected: the
  lifecycle in `specs/README.md` gained a `superseded` status (abandoned or replaced, never
  shipped — distinct from `done`), 9 shipped specs moved to `done`, and 20 moved to `superseded`
  (`agent-dashboard`, `workspace-memory-v1`, and the whole `depot-hardening` epic, which its own
  header already described as superseded while its sub-specs read `ready`). No spec outside
  `specs/templates/` now claims to be awaiting a build run. Residual: the gate check this seed
  suggested — that a spec marked `ready` or `building` is not already behind a merged PR — is not
  built, so nothing stops the drift recurring.

- **`.claude/` here is a stale harness travel — owned by harness task T2.1, not by depot.**
  Found 2026-09-09 while planning D6. Depot's `.claude/skills/` still tells planning runs to
  write `specs/<slug>.thoughts.md`, which `.claude/rules/specs.md` in the same tree calls
  retired. The harness (`davis-cohen-3/agentic-engineering-harness`) is **already correct**:
  `core/skills/{brainstorm,grill,write-plan}` all write `.workspace/LOG.md`, and `grill-me` —
  the name depot still carries — lives in `packs/retired/`. So there is nothing to fix upstream;
  depot simply has not re-adopted. The migration belongs to that repo's
  `specs/harness-standardization/` epic (task **T2.1**; the older `07-migrate-depot.md` is
  banner-marked superseded, evidence still good). Do not re-travel `.claude/` ad hoc — that
  creates the third mirror T2.1 exists to collapse. Depot's *artifacts* were already brought
  into line by hand (the thoughts file retired, `.workspace/LOG.md` and `MISSION.md` in use);
  only the skill copies are stale.

- **Shell follow-ups (from the [shell rebuild](./shell-rebuild/README.md) epic).** Two pieces the
  rebuild deliberately left out: a **file browser** — the daemon has no directory-listing endpoint,
  so the file pane still takes a typed path; and **session titles** — sessions are named by their
  launcher with an ordinal, with no way to rename one.
