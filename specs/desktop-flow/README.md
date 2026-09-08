<!-- T3 epic index — shared context + ordered task list. One run builds ONE sub-spec;
     the epic is never built in a single run. Sub-specs link back here, never restate. -->
# Epic: desktop flow — the rail shows the work, and gets you into it

**Why:** after the shell rebuild the phone "is working pretty well" but the desktop is not the
experience Conductor, the Claude Code desktop app and Codex desktop give when moving between
worktrees and chats. Measured on the live shell (thoughts.md 2–4): 27 worktrees across 4
projects with 3 live sessions; 12 names and 12 branches truncated in the 300px rail;
`san-antonio` and `san-antonio-v1` indistinguishable; the rail scrolls while the 1140px stage
sits on "Select a worktree". 21 of the 27 rows are worktrees created, worked in without a
commit, and abandoned 37–78 days ago (thoughts.md 23–24). And the one daily complaint: clicking
a worktree re-labelled the bar but left the previous worktree's terminals on the stage —
a safety hazard, since Trash acts on the selected worktree (thoughts.md 10–12).

**Exit criterion:** sitting down at the desktop shows the handful of worktrees actually being
worked on and gets into one in a click; selecting a worktree shows its work; dead worktrees
are visible as dead, grouped out of the way, and cleared in one guarded action rather than
twenty menu trips.

## Shared context (linked ONCE here; sub-specs point back, never restate)
- `./thoughts.md` — the decision thread (numbered DECISION / RESEARCH / CONSTRAINT entries).
  Each sub-spec names the entries it resolves.
- `web/src/App.tsx` — the shell. After 01, `selectWorktree` is the only writer of selection and
  the only place the pane deck is replaced; `handleTrash` is the single-worktree destructive
  path every bulk action must reuse.
- `web/src/components/Rail.tsx` (+ `Rail.test.tsx`), `EmptyStage.tsx`, `ContextBar.tsx` — the
  desktop surfaces. `web/src/tree-model.ts` (+ test) — pure derivations from the tree
  (`sessionLabels`, `byAge`, `gitSummary`, …): new pure logic goes here, tested there.
- `src/depot/worktrees.py` (`discover`, `_status`, `parse_status_branch`) and
  `src/depot/daemon/tree.py` (`build_tree`, `WorktreeNode`) — where a per-worktree fact is
  computed and how it reaches `/api/tree`. Seams: `tests/test_worktrees.py`,
  `tests/test_daemon_tree.py`.
- `web/src/api-types.ts` + `web/src/api-schema.json` — generated; `make contract-sync` after
  any `/api/*` model change (`agent_docs/configuration.md`, `AGENTS.md`).
- `web/src/App.test.tsx` — the frontend seam: `vi.hoisted` mocks of `./api.ts` and
  `./useEvents.ts`, panes stubbed, queries by `aria-label`, `window.confirm` via `vi.spyOn`.
- **Scratch registry recipe** — `specs/shell-rebuild/README.md` › *Shared context*. Never the
  prod daemon on 33768 or the `depot` tmux socket.

## Tasks (ordered; each is ONE build run)
| #  | Sub-spec | Deps | Hotspots | Status |
|----|----------|------|----------|--------|
| 01 | [selecting a worktree navigates to it](./01-selection-navigates.md) | — | — | done |
| 02 | [worktree lifecycle: staleness, grouping, guarded bulk trash, active-work stage](./02-worktree-lifecycle.md) | 01 | trash (destructive path), `/api/tree` contract | ready |

## Sequencing & integration
Two build runs, 01 → 02, each on its own branch and PR. 01 shipped and deployed on 2026-09-08
(#35). 02 depends on 01's selection helper (its bulk trash reuses the single-trash post-step)
and adds the one daemon field this epic needs. The ⌘K palette, keyboard traversal and a rail
filter are deferred until 01+02 have been lived with (thoughts.md 29).

## Epic-level decisions (settled; sub-specs inherit, don't re-litigate)
- **Lifecycle first, then navigation chrome; no re-layout** (9). The rail stays the home; the
  stage grows an active-work view instead of "Select a worktree".
- **The selection→stage disconnect went first** (14) — the measured daily complaint with a
  safety argument. Landed as 01.
- **The stage belongs to the selected worktree** (16–21, 34–36): the context bar and the stage
  can never describe different worktrees. Every later feature that opens panes or changes
  selection goes through 01's helper.
- **No auto-archive** (25). Nothing is hidden by a heuristic; the app shows what it knows and
  makes acting on it cheap (26). The user decides.
- **Bulk trash is the client looping the per-worktree route** (27–28): no new destructive
  surface in the daemon; every existing guard applies per worktree; dirty worktrees are
  skipped and named, never force-discarded in bulk.
- **Staleness cut is 30 days** (33), from the measured gap (26d → 37d).
- **CSS-only readability fix**: the name never shrinks, the branch absorbs truncation (31).
- **Dialogs stay `window.confirm`**; no custom modal system (inherited from the shell rebuild).

## Binding a build run to a sub-spec
Each run points at the specific sub-spec, not this index (`.workspace/MISSION.md` `spec:` —
see ../README.md).
