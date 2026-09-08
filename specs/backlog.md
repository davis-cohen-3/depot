# Backlog — parked product commitments

Commitments Depot intends to keep but that have no active spec yet. Each entry is a seed for
a future `brainstorm → grill-me → write-plan` pass, not a design. The historical Textual-era
write-ups these came from (`docs/roadmap/`, removed 2026-07-22) live in git history.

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

- **Shell follow-ups (from the [shell rebuild](./shell-rebuild/README.md) epic).** Two pieces the
  rebuild deliberately left out: a **file browser** — the daemon has no directory-listing endpoint,
  so the file pane still takes a typed path; and **session titles** — sessions are named by their
  launcher with an ordinal, with no way to rename one.
