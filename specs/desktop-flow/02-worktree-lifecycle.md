<!-- Sub-spec of specs/desktop-flow/ (task 02). Shared context and the decision thread live in
     ./README.md and ./thoughts.md — link to them, don't restate. One build run executes this
     file; its four tasks are checkpoints, and a builder nearing its context limit hands off
     with the `handoff` skill rather than cutting scope. -->
---
status: ready
tier: T3
hotspots: [trash, api-contract]
---

# 02 · Worktree lifecycle: staleness on the row, stale grouping, guarded bulk trash, active-work stage

> Part of the [desktop flow](./README.md) epic — read its **Shared context** and **Epic-level
> decisions** first. Planning thread: [`./thoughts.md`](./thoughts.md) entries 22–31, 33 and
> 37–41 are this sub-spec. Do not re-litigate them.

## Problem / Solution / User stories

- **Problem:** the rail faithfully renders 27 worktrees of which 21 are dead — created, worked
  in without a commit, and untouched for 37–78 days (thoughts.md 23–24). Nothing on a row says
  so; clearing them is 21 trips through ⋯ → Trash → confirm; and with nothing selected the
  1140px stage says "Select a worktree" while three agents are live somewhere in the rail.
  Separately, a row puts name and branch on one line competing for 300px, so the *name* is
  what gets truncated — `san-antonio` vs `san-antonio-v1` read as `san-ant…` / `san-antoni…`.
- **Solution:** the daemon reports when a worktree was last touched; the rail shows the age on
  every row, sinks stale worktrees under a collapsed per-project divider, and offers a select
  mode whose Trash loops the existing per-worktree route with every guard intact, skipping and
  naming anything with something to lose. The empty stage lists live sessions and recent
  worktrees. The name never shrinks; the branch does.
- **Key user stories:**
  1. As the operator, I want each row to show how long ago the worktree was touched, so that I
     can tell live work from leftovers at a glance.
  2. As the operator, I want stale worktrees grouped out of the way but never hidden without a
     count, so that the rail opens at its steady state and nothing disappears silently.
  3. As the operator, I want to trash many dead worktrees in one confirmed action, so that
     clearing twenty is one trip, while anything with uncommitted changes, a running dev app,
     or a live session is left alone and named.
  4. As the operator, when nothing is selected I want the stage to show my live sessions and
     recent worktrees, so that I can get into the work in one click.
  5. As the operator, I want `san-antonio` and `san-antonio-v1` to read as different rows.

## Approach & design   (RESOLVED — execute, do not re-decide)

### 1 · `touched_at` on every worktree (daemon; the one `/api/*` change in this epic)
The browser cannot see mtimes, so staleness is a daemon fact. This contradicts the expectation
in thoughts.md 25 that 02 needs no `contract-sync`; it does (additive, read-only).

- **Definition.** `touched_at` is the newer of (a) the committer time of `HEAD`
  (`git log -1 --format=%ct HEAD`) and (b) the mtime of every path that
  `git status --porcelain=v1` lists — modified, added, renamed (the new name), and untracked
  (`??`, which may be a directory: stat it as-is). Deleted or unstat-able paths are skipped.
  Bound (b) to the first 500 paths so a dumped `node_modules` cannot stall the tree. An unborn
  branch (no commits, `git log` fails) falls back to the worktree directory's own mtime.
  Serialise as ISO-8601 UTC in the same format the daemon uses for `created_at`.
- **Why this definition.** Measured over the real registry on 2026-09-08 (thoughts.md 40): the
  newest tracked-file mtime, the worktree dir mtime and the git `HEAD` mtime agree within a
  day on all 27 worktrees; this definition tracks them within a day at a cost of one extra
  subprocess per worktree, and reproduces the gap the 30-day cut sits in (26.0d → 37.3d).
- **Where.** `worktrees.Worktree` gains `touched_at: str`; `_status` computes it beside the
  existing `git status --porcelain=v1 --branch` call, and stays inside `discover`'s thread
  pool (one more subprocess per worktree is acceptable; do not add a cache). Add a pure
  `status_paths(text) -> list[str]` next to `parse_status_branch` rather than widening that
  function's tuple — porcelain v1 lines are `XY path` and `XY old -> new` for renames.
  `tree.WorktreeNode` gains `touched_at: str | None` — `None` for `missing` rows, which have
  no checkout. `build_tree` passes it through. Then `make contract-sync` and commit the
  regenerated `web/src/api-schema.json` + `api-types.ts`; add the field to the `Worktree`
  paragraph of `agent_docs/data-model.md`.
- **Not a signal:** the git index mtime (the daemon's own `git status` may rewrite it) and
  `git log` alone (21 of 27 worktrees have no commit of their own; a live agent editing
  without committing would read as dead).

### 2 · Staleness model, age label, stale grouping, name-wins CSS (client)
Pure logic in `web/src/tree-model.ts`, tested in `tree-model.test.ts`:
- `STALE_AFTER_MS = 30 × 86 400 000` (thoughts.md 33).
- `isStale(node, now)`: `false` when any session on the node has `state === 'live'` (an
  `exited` session is a leftover and does not count); otherwise `true` when `touched_at` is
  null (a `missing` row) or `now − touched_at ≥ STALE_AFTER_MS`. A live session at any age is
  never stale (abu-dhabi: live codex, untouched 78 days).
- `formatAge(touchedAt, now)`: `now` (< 1h), `Nh` (< 24h), `Nd` (< 14d), `Nw` (< 8w),
  `Nmo` (≥ 8w, `floor(days / 30)`); `null` → `''` (the row shows `missing` instead of a branch
  already).
- `now` is a prop: `App` passes `Date.now()` at render to `Rail` and `EmptyStage`; tests pass a
  fixed value. No timer — labels refresh whenever the tree does; minute-level drift is fine.

`web/src/components/Rail.tsx`:
- **Row:** after `.rail-ahead`, a `<span class="rail-age">` with the formatted age (every row,
  thoughts.md 39). A stale row carries class `stale` on `.rail-worktree`; its name takes the
  same muted colour `.missing` already uses. Dirty dot, ↑N and the dev badge are unchanged.
- **Grouping, per project:** non-stale rows first, in tree order (which `discover` already
  makes alphabetical) — *no* ordering by recency: rows must not jump while agents write. Then,
  only when the project has stale rows, one divider row
  `<button class="rail-stale-toggle" aria-expanded aria-label="Show N stale worktrees in <project>">`
  reading `N stale` with a chevron, then the stale rows, alphabetical, muted. The group starts
  **collapsed** (thoughts.md 37); the toggle is local component state, never persisted (a
  reload returns to the steady state; that is the point). Two exceptions to collapsing: the
  **selected** worktree's row is always rendered (above the divider while selected), and
  **select mode** (§3) expands every stale group for its duration.
- **Name wins** (thoughts.md 31): `.rail-worktree-name { flex: 0 0 auto; max-width: 70%; }`
  keeping `.truncate` for the pathological case; `.rail-worktree-branch { flex: 1 1 auto;
  min-width: 0; }`. No change to row height, layout, or the 300px / 260px rail widths. The
  longest real name is 24 characters and fits at both widths; branches run to 33 and absorb
  the ellipsis.

### 3 · Select mode and guarded bulk trash (client only; the trash hotspot)
- **Entering.** A `Select` quiet-button in the rail header (`aria-label="Select worktrees"`,
  desktop only) toggles `selecting` in `App`. In select mode every non-`missing` worktree row
  gets a leading `<input type="checkbox" aria-label="Select <name>">` (a missing row cannot be
  trashed: the route 404s); each stale divider gets a `Select all stale in <project>` control
  that checks exactly that project's stale, non-missing rows; a rail footer shows
  `N selected`, `Trash N…` (disabled at 0) and `Cancel`. Row clicks still select the worktree
  as today; checking a box changes only the checked set, never the selected worktree (the
  checkbox is the only multi-select control). Leaving select mode clears the set. The checked
  set (`Set<"project/worktree">`) lives in `App`.
- **Confirm once.** `window.confirm` with
  `Trash N worktrees? This removes their Git checkouts.` followed by the names, the first 12
  then `+K more`. Dialogs stay `window.confirm` (epic decision).
- **Loop, sequentially, through the existing route** (thoughts.md 27): for each target in rail
  order, `trashWorktree(project, worktree)` — `confirmed: true`, `allow_dirty: false`.
  **Never send `allow_dirty: true` from bulk** (thoughts.md 28). Per result:
  - success → the same post-trash step `handleTrash` uses (if it was the selected worktree,
    `selectWorktree(null)`), no refresh yet;
  - `dirty_worktree` → skip, record under "uncommitted changes";
  - `dev_app_running` → skip, record under "running dev app";
  - anything else (a 502 archive-hook abort, a network error) → **stop**; the remaining targets
    are not attempted and are reported as such.
  Additionally, a target with a session in **state `live` is skipped client-side before the
  call** and recorded under "live session" (thoughts.md 41; an `exited` session does not
  block): the daemon kills a trashed worktree's
  sessions by design, but bulk only ever removes what has nothing to lose.
- **Finish.** Leave select mode; `refresh()` once (the daemon's per-item `tree_changed` events
  will have refetched along the way — the client's own refresh is still once, at the end).
  If anything was skipped or the loop stopped, put one dismissible message in the existing
  error strip (`role="alert"`):
  `Trashed 12. Skipped 3 with uncommitted changes: abuja, asuncion, lisbon. Skipped 1 with a
  running dev app: post-g3.` and, when stopped, `Stopped at <name>: <error>; 4 not attempted.`
  A fully successful batch shows no message — the rows are gone.
- **Not touched:** the daemon's trash route and its ordering (confirmation → dirty → dev-app
  → archive hook → kill owned sessions → force-remove, under both locks). No bulk endpoint.
  Single-worktree trash (the ⋯ menu and the phone sheet) is unchanged, including its
  dirty-retry confirm.

### 4 · Active-work empty stage (client)
`EmptyStage` with **no selection** (today: "Select a worktree") renders two lists, desktop only:
- **Live sessions** — every session in state `live` in the tree, assigned and unassigned, as rows
  labelled like the rail (`label · worktree`, project meta; unassigned rows use
  `unassignedLabel`), ordered newest first with `byAge` reversed. Click → the same
  `handleOpenSession` the rail uses (opens the pane and selects its worktree — 01's rule).
- **Recent worktrees** — up to 5 non-stale, non-missing worktrees ordered by `touched_at`
  descending, as `name` + `project / branch` rows. Click → `handleSelectWorktree`.
- Both lists empty → `Select a worktree`, as today. The selected-worktree branch of
  `EmptyStage` (launch buttons, `checkout missing`) is unchanged. Nothing changes on the phone.

### Data model / contracts
One additive field on `/api/tree`'s `WorktreeNode`: `touched_at: string | null`. No other
route changes. No new persisted client state: the collapsed state, select mode and the checked
set are in-memory only; `depot.selected.v1` and `depot.panes.v1` are untouched.

### Error & edge handling
- A worktree whose `git log` fails (unborn branch) → `touched_at` from the directory mtime.
- `missing` rows: `touched_at` null → stale unless a session is live; no checkbox; excluded
  from "recent".
- A selected worktree that becomes stale (its last session ends) stays rendered above the
  divider while selected.
- Select mode while a trash is in flight: the footer's `Trash…` is disabled until the loop
  finishes; `Cancel` stays enabled and only clears the checked set.
- The bulk confirm is cancelled → nothing is called, select mode stays as it was.

### Test seam & prior art
- Backend: `tests/test_worktrees.py` (mirror the `parse_status_branch` tests for
  `status_paths`; a real repo in `tmp_path` for `_status`: commit, then write a file, assert
  `touched_at` moves), `tests/test_daemon_tree.py` (`build_tree` carries the field; `missing`
  → `None`; update the `fields()`-based shape test).
- Client: `web/src/tree-model.test.ts` for `isStale` / `formatAge`; `Rail.test.tsx` for the
  age label, the `stale` class, the divider count and its collapsed/expanded rendering, the
  selected-row exception, checkboxes in select mode; `App.test.tsx` for the bulk flow
  (mocks: `trashWorktree` resolving, then rejecting with `dirty_worktree`, then with a 502 —
  assert call args, order, the stop, the summary text, one `fetchTree` refresh at the end) and
  the active-work stage. Build fixtures with the existing `worktree()` / `session()` /
  `treeOf()` factories plus a `touched_at` default.

## Task decomposition   (ordered; checkpoints of ONE build run)
1. Daemon `touched_at`: `status_paths`, `_status`, `Worktree`, `WorktreeNode`, `build_tree`,
   tests, `make contract-sync`, `agent_docs/data-model.md` — deps: none.
2. Client staleness model + age label + stale grouping with the collapsed divider + name-wins
   CSS — deps: #1.
3. Select mode + guarded bulk trash + the summary message — deps: #2.
4. Active-work empty stage — deps: #2.

## Acceptance criteria
- [ ] #1: every non-missing worktree on `/api/tree` carries `touched_at` equal to the newer of
      HEAD's commit time and the mtime of the paths `git status --porcelain=v1` lists; a
      `missing` row carries `null`; `make check`'s `contract-check` passes with the regenerated
      types committed.
- [ ] #2: each rail row shows its age label; a row with no session in state `live` and `touched_at` ≥ 30d
      old renders with `stale` under its project's `N stale` divider, which starts collapsed
      and shows the right count; a live session at any age is not stale; the selected worktree's
      row is rendered even when its group is collapsed; active rows keep tree order.
- [ ] #2: `san-antonio` / `san-antonio-v1` with 33-character branches render untruncated at
      the 300px and the 260px rail widths (screenshots; jsdom cannot assert layout).
- [ ] #3: in select mode, checkboxes appear on non-missing rows only; `Select all stale in
      <project>` checks exactly that project's stale rows; `Trash N…` asks once, naming the
      targets; the client calls the trash route once per target with `confirmed: true` and
      `allow_dirty: false` and never with `allow_dirty: true`; dirty, dev-app-running and
      live-session targets are skipped and named; an unexpected failure stops the loop and the
      remainder is reported as not attempted; the client refreshes once at the end; a trashed
      selected worktree clears the selection.
- [ ] #4: with nothing selected, the stage lists every live session and up to 5 non-stale
      worktrees by recency; a session row opens that session and selects its worktree; a
      worktree row selects it; both lists empty → `Select a worktree`.
- [ ] Phone behavior is unchanged: `useIsPhone` cases in `App.test.tsx` still pass; no phone
      surface gains a control.
- [ ] `make check` green.

## Out of scope
- Everything under **Parked** in `./thoughts.md`: the ⌘K palette, keyboard traversal, a rail
  filter, collapsible projects, warm panes, the attention signal.
- Auto-archive or any heuristic hiding (25); a bulk endpoint (27); `allow_dirty` from bulk
  (28); ordering rows by recency; persisting the collapsed state or the checked set.
- The phone: no age on cards, no select mode, no active-work list (the phone list already
  shows sessions inline).
- Session titles / renames; PR status; any `/api/*` change beyond the one field.

## Risk hotspots touched
- **Trash — the repo's one destructive path.** The daemon route is untouched, but this
  sub-spec adds a client loop over it. Engage `reviewer-security` to confirm: one confirm that
  names every target; `allow_dirty` never `true` from bulk; live-session, dirty and dev-app
  targets skipped and named; the loop stops on any unexpected error; the per-worktree ordering
  (archive hook first, kill owned sessions, force-remove, both locks) is byte-identical.
- **`/api/tree` contract.** Additive field; `make contract-sync`; the generated files are
  committed, never hand-edited.

## Context pointers
- `src/depot/worktrees.py` — `_status`, `parse_status_branch` (+ its tests), `discover`'s pool.
- `src/depot/daemon/tree.py` — `WorktreeNode`, `build_tree`'s worktree loop and `missing` rows.
- `web/src/components/Rail.tsx` — `WorktreeRow`, `ProjectGroup`; `web/src/styles.css`
  `.rail-worktree-*`, `.rail-ahead`, `.rail-dirty-dot`, `.truncate`, `--rail-width`.
- `web/src/App.tsx` — `handleTrash` (the post-trash step to reuse), `selectWorktree`,
  `handleOpenSession`, `handleSelectWorktree`, the error strip.
- `web/src/components/EmptyStage.tsx` — the no-selection branch.
- `web/src/tree-model.ts` — `byAge`, `sessionLabels`, `unassignedLabel`, `allSessions`.

## Verification
- gate: `make check`.
- verify-before-done, against a `DEPOT_ENV=dev` daemon on the scratch registry
  (`specs/shell-rebuild/README.md`), extended: add `san-antonio` and `san-antonio-v1` with
  33-character branches; backdate three worktrees past 30 days (commit with
  `GIT_COMMITTER_DATE`/`GIT_AUTHOR_DATE` 40 days ago and `touch -t` their files), leave `gamma`
  dirty (its `notes.md`), start the dev app on one stale worktree, launch a session in another.
  In the Browser at 1440×900 and at 900px wide (260px rail): the ages read correctly; the stale
  divider shows the count collapsed; the two san-antonio names are untruncated; select mode →
  `Select all stale` → `Trash N…` → confirm → the dirty, dev-app and live-session ones survive
  and are named in the strip, the rest are gone, the tree refreshed once; with nothing selected
  the stage lists the live session and recent worktrees. Report with screenshots. Tear down the
  daemon and `tmux -L depot-dev kill-server`.

## Resolved decisions   (from ./thoughts.md — do NOT re-litigate)
- No auto-archive; surface staleness and make acting on it cheap; the user decides (25, 26).
- Bulk trash is the client looping the per-worktree route; refresh once at the end (27).
- Bulk skips dirty worktrees and names them; one confirmation for the batch; no
  force-discard checkbox (28).
- Name never shrinks; branch absorbs truncation; CSS-only (30–31).
- Staleness cut is 30 days (33).
- Stale groups start collapsed, count always visible, toggle not persisted (37).
- Bulk trash is a select mode with checkboxes plus a per-project "select all stale" (38).
- The age label is on every row; stale rows are additionally muted (39).
- `touched_at` is a daemon field (HEAD commit time vs. porcelain-listed mtimes), so 02 does
  need `contract-sync` after all; measured basis recorded (40).
- Bulk also skips worktrees with a live session, client-side, and names them (41 — build-time
  decision, not grilled; veto by editing §3 before the build).
