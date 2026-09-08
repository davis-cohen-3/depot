<!-- Sub-spec of specs/desktop-flow/ (task 01). Shared context and the decision thread live in
     ./thoughts.md — link to it, don't restate. One build run executes this file. -->
---
status: done
tier: T2
hotspots: []
---

# 01 · Selecting a worktree navigates to it

> Planning thread: [`./thoughts.md`](./thoughts.md) — entries 10–21 and 32 are this sub-spec.
> Do not re-litigate them.

## Problem / Solution / User stories

- **Problem:** selecting a worktree in the rail re-labels the context bar but leaves the stage
  showing the *previous* worktree's terminals. `handleSelectWorktree` (`web/src/App.tsx:230`)
  sets `selected` and never touches `panes`. Reproduced on the live shell: select `Browser-use`
  → open its `claude` session → click `abu-dhabi`; the bar reads `SMOKE-SCREEN / ABU-DHABI`
  while the stage still shows `claude · Browser-use`. This is not only navigation friction —
  every control in that bar (Launch, Start dev, Diff, File, and **Trash** under ⋯) acts on the
  selected worktree while a different worktree's live agent fills the screen. Trash is the
  repo's one destructive path.
- **Solution:** the stage belongs to the selected worktree. Changing selection closes the open
  panes and opens the newly selected worktree's sessions. The context bar and the stage can
  never describe different worktrees.
- **Key user stories:**
  1. As the operator, when I click a worktree in the rail I want its terminals on screen, so
     that I don't have to click each session individually to get where I asked to go.
  2. As the operator, I want the actions in the context bar to always apply to what I am
     looking at, so that Trash cannot act on a worktree I cannot see.
  3. As the operator, when I click a worktree with nothing running I want an unambiguous empty
     stage with its launch buttons, rather than another worktree's leftover terminals.

## Approach & design   (RESOLVED — execute, do not re-decide)

Chosen approach: **selection owns the stage.** A change of selected worktree replaces the pane
deck with that worktree's sessions. Rejected during grilling (thoughts.md 16–20): keeping the
previous worktree's panes warm behind a per-worktree cap (Davis: "should just close them …
easier"), and remembering a per-worktree pane set (makes selection history-dependent).

### The rule
One rule, no modes: **when the selected worktree changes, close every open pane, then open the
new worktree's live sessions, newest first, up to the existing 3-pane cap.**

- "Changes" means the `{project, worktree}` pair differs from the previous selection.
  Re-selecting the already-selected worktree is a no-op — it must not churn panes.
- Ordering reuses the existing `byAge` comparator in `web/src/tree-model.ts:14` (ISO `created_at`,
  `id` breaking ties), **reversed** — newest first. It is currently module-private: **export it**
  rather than writing a second comparator, so session ordinals (`sessionLabels`) and pane order
  cannot drift apart. The daemon does not order `sessions` (`tree.py` sorts only missing names
  and launchers), so the client must sort — do not assume tree order.
- Only sessions become panes. The dev app stays a badge that opens its pane on click, as today.
- Diff and file panes are not restored (thoughts.md 20). They open on demand from the context
  bar and refetch anyway.
- A worktree with no live sessions clears the stage; `EmptyStage` already renders the selected
  worktree's launch buttons.

### The explicitly-opened session always wins
Clicking a session row in a *different* worktree both changes selection and asks for that
specific session. Naively applying the rule would open "the 3 newest" and could omit the very
row that was clicked (a worktree with 4+ sessions). Resolved: **the explicitly-opened session
is always one of the opened panes**; remaining slots fill with that worktree's other sessions,
newest first, up to the cap. The same holds for a deep link and for a launch, which opens the
session it just created.

### Selection is changed by, and only by
`handleSelectWorktree` (rail row), `handleOpenSession` (rail session row — sets selection to the
session's worktree), `handleOpenDev` (dev badge), `handleLaunch` (after `launchSession`
resolves), `handleCreateWorktree` (selects the created worktree), and `handleTrash` (clears
selection when the trashed worktree was selected). Route all of them through **one** helper so
the rule cannot be applied inconsistently — that helper is the single place panes are replaced.
Added during the build (thoughts.md 34–36): `handleStartDev` (after `startDevApp` resolves — a
dev start that lands after the rail moved on follows its worktree exactly like a launch) and the
phone's `handleOpenActions` (card header), which had to go through the same helper or the
selection the helper tracks would drift from the one on screen.

### Unassigned sessions
`handleOpenSession`'s `else` branch (a session whose worktree is gone) must **clear the
selection** (`setSelected(null)`) and show only that session's pane. Its pane belongs to no
worktree, so a context bar would offer Trash for something not on screen. `contextBar` already
renders only when a worktree is selected, so this needs no new conditional.

### Data model / contracts
No `/api/*` change. No new persisted state. `depot.selected.v1` and `depot.panes.v1` keep their
current shapes and validation. A terminal `Pane` still carries only `session`
(`web/src/usePanes.ts`); attributing one to a worktree goes through the tree, as `sessionIndex`
in `App.tsx` already does for titles — **do not add a worktree field to `Pane`**.

### Interaction with the restore path
The mount-time restore (`App.tsx`, `layoutHydrated`) runs before any selection change and must
keep working unchanged: a restored deck is not "a selection change" and must not be wiped by
this rule. Guard on the previous selection being defined, the same way the tree-drop effect
added in the phone work guards on a previous tree.
One addition (thoughts.md 35): storage written before selection owned the stage — or by another
tab — can pair a stored selection with another worktree's panes; on restore those panes are
dropped so the bar and the stage agree from the first paint. With no stored selection the deck
is kept as it was.

### Error & edge handling
- Selecting a **missing** worktree (`missing: true`, no sessions) clears the stage — same as any
  sessionless worktree; no special case.
- A worktree with more than 3 sessions opens the 3 newest (plus the pinning rule above).
- The 3-pane cap and `usePanes.open`'s oldest-eviction are unchanged; this sub-spec only decides
  *what* is opened, never how the deck evicts.

### Test seam & prior art
`web/src/App.test.tsx` — the established seam: `vi.hoisted` mocks of `./api.ts` and
`./useEvents.ts`, panes stubbed, queries by `aria-label`. Mirror
`'a session row click shows its session and selects the worktree'` (line 205) for construction,
and the tree-drop test added in the phone work for the "previous value" guard pattern. Build
fixtures with the existing `worktree()` / `session()` / `treeOf()` factories — never index
mutation (`noUncheckedIndexedAccess`).

**Existing tests this changes** (the builder must update them, not work around them):
- `'a fourth pane evicts the oldest of three'` (line 220) — four sessions in ONE worktree, so
  the deck still fills from one selection; it should now reach 3 panes via selection and the
  4th via an explicit row click. Rewrite to assert eviction still holds under the new opening
  rule rather than deleting it.
- `'diff and file panes open from the context bar'` (line 259) and the dev-app tests (269, 303)
  — these act within one selected worktree and must keep passing unchanged. If they break, the
  helper is firing on same-worktree actions, which is a bug.

## Task decomposition   (ordered)
1. One helper that changes selection and replaces the deck (close all, open the worktree's
   sessions newest-first to the cap, with an optional "always include this session"), used by
   every selection-changing call site — deps: none.
2. Route `handleSelectWorktree`, `handleOpenSession`, `handleOpenDev`, `handleLaunch`,
   `handleCreateWorktree` and `handleTrash` through it; unassigned sessions clear selection —
   deps: #1.
3. Update the affected `App.test.tsx` tests and add cases for the new rule — deps: #2.

## Acceptance criteria
- [ ] #1: selecting a different worktree closes the previous panes and opens the new worktree's
      sessions newest-first, capped at 3; re-selecting the same worktree changes nothing.
- [ ] #1: a worktree with 4+ sessions where a specific session is clicked opens that session
      plus the next newest, and the clicked one is always present.
- [ ] #2: after selecting a worktree, the context bar's worktree and every pane on the stage
      refer to the same worktree — asserted directly, since this is the safety property.
- [ ] #2: selecting a worktree with no sessions leaves no panes and shows its launch buttons.
- [ ] #2: opening an unassigned session clears the selection and renders no context bar.
- [ ] #2: launching, starting the dev app, and opening diff/file within the selected worktree do
      not clear the deck (they add panes as today).
- [ ] #3: the restored-layout path still yields its panes on first load.
- [ ] Phone behavior is unchanged: `useIsPhone` cases in `App.test.tsx` still pass.
- [ ] `make check` green.

## Out of scope
- Everything in `./thoughts.md` under **Parked**: the ⌘K palette, keyboard traversal, rail
  filter, collapsible projects, keeping the previous worktree's panes warm.
- Sub-spec 02 (staleness display, multi-select trash, the name-wins truncation fix). Not yet
  written; do not anticipate it.
- Any `/api/*` change; any change to the 3-pane cap or the eviction policy.
- The re-layout option (content-first home, session tabs) — rejected in thoughts.md 9.

## Risk hotspots touched
None of the base set. **But** the property being fixed is a safety one — the context bar's
Trash acting on an unseen worktree — so acceptance criterion #2's "bar and stage always agree"
must be asserted in a test, not merely observed. No `reviewer-security` gate required: this
sub-spec adds no destructive path, no network surface, and no terminal-I/O change.

## Context pointers
- `web/src/App.tsx` — `handleSelectWorktree:230`, `handleOpenSession:241`, `handleOpenDev`,
  `handleLaunch`, `sessionIndex`, `layoutHydrated`, `activePane`.
- `web/src/usePanes.ts` — `open` / `close` / `replace`; `replace` is the natural primitive for
  "close all then open these".
- `web/src/tree-model.ts:14` — `byAge`, to reuse reversed.
- `web/src/App.test.tsx` — the seam and the tests listed above.

## Verification
- gate: `make check`.
- verify-before-done, against a `DEPOT_ENV=dev` daemon on the scratch registry from
  `specs/shell-rebuild/README.md` (**never** the prod daemon on 33768), in the Browser pane at
  1440×900: open a session in worktree A, click worktree B in the rail, and confirm the stage
  shows B's sessions and the context bar reads B — the exact sequence that reproduced the bug.
  Then click a sessionless worktree and confirm the stage clears to its launch buttons. Report
  with screenshots.

## Resolved decisions   (from ./thoughts.md — do NOT re-litigate)
- The stage belongs to the selected worktree, not to a global deck (16).
- Panes are **closed** on switch, not kept warm; the lost scroll position is accepted and
  revisitable (17).
- Selection opens **all** the worktree's sessions to the 3-pane cap; the dev app stays a badge (18).
- A sessionless worktree clears the stage — no exceptions, no confirm dialog (19).
- Diff/file panes are not restored on selection (20).
- An unassigned session clears the selection (21).
- 01 ships on its own, ahead of 02 (32).
- A Start dev that lands after the rail moved on follows its worktree, like a launch (34).
- A restored deck is trimmed to the stored selection's panes; no selection keeps the deck (35).
- The rule applies on the phone too, where it is invisible; a phone rotated past the 720px
  breakpoint renders the desktop stage from the same deck, so the phone cannot be exempt (36).
