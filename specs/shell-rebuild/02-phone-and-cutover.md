<!-- Sub-spec of specs/shell-rebuild/ (T3, task 02). NARROWER than a standalone T2: shared
     context lives in ./README.md — link to it, don't restate. One build run executes this file. -->
---
status: ready
tier: T3
hotspots: [terminal-I/O]
---

# 02 · Phone: card list, terminal with key bar, worktree actions sheet; cutover

> Part of the [shell rebuild](./README.md) epic — read the epic's **Shared context** and
> **Epic-level decisions** first; this sub-spec assumes them and does not repeat them.
> **Depends on [01](./01-desktop-shell.md)**: it builds on 01's `tree-model.ts`, `useIsPhone`,
> `LaunchMenu`, `NewWorktreeForm`, `PaneMenu`, and the `send()` helper in `TerminalPane`.
> The layouts to build are `./design/PhoneList.dc.html`, `PhoneTerminal.dc.html`, and
> `PhoneActions.dc.html`.

## Goal
Replace 01's phone fallback with the approved phone screens so the whole daily loop works from
a 390px screen with one tap per step, then finish the epic: docs updated, dead code gone, and a
real desktop-plus-phone walkthrough recorded.

## Approach & design (resolved — execute, don't re-decide)

### Files
New:
- `web/src/components/PhoneList.tsx` — the card list.
- `web/src/components/WorktreeSheet.tsx` — the bottom sheet of actions for one worktree.
- `web/src/components/KeyBar.tsx` — esc / tab / ctrl / arrows.
- `web/src/keybar.ts` — pure helpers: `keySequence(key, applicationCursorKeys)` and
  `withStickyCtrl(chunk, armed): { data: string; armed: boolean }`.
- Tests: `PhoneList.test.tsx`, `WorktreeSheet.test.tsx`, `keybar.test.ts`, phone cases added
  to `App.test.tsx`.

Changed:
- `web/src/App.tsx` — phone routing below; `sheet: {project, worktree} | null` state.
- `web/src/components/TerminalPane.tsx` — optional `keyBar` prop rendering `KeyBar` under the
  terminal and wiring it to `send()`; on the phone the pane header becomes the 56px bar from
  `PhoneTerminal.dc.html` (back button, label, worktree, live dot, ⋯).
- `web/src/styles.css` — phone rules under `@media (max-width: 720px)`, safe-area insets.
- `agent_docs/code-map.md` (web section), `agent_docs/architecture.md` ("Canonical surface" —
  add one sentence: the shell's phone layout is list → pane; nothing else changes),
  `agent_docs/testing.md` (the real-acceptance walkthrough now names the phone key bar).

Deleted: 01's fallback rendering in `App.tsx` (the rail-as-list branch).

### Phone routing (in `App.tsx`, read only when `useIsPhone()`)
```ts
phoneView: 'list' | 'pane'; activePaneId: string | null; sheet: {project; worktree} | null
```
- List → tapping a session row opens its pane (`open`, evicting), sets `activePaneId`, and
  `phoneView = 'pane'`. Tapping a card header (or its ⋯) opens the sheet for that worktree.
  Tapping "Launch a session" on an empty card opens the sheet.
- Sheet actions: each launcher button → `launchSession` → open the terminal pane →
  `phoneView = 'pane'`, sheet closed. Start/Stop dev → existing handlers; Start also opens the
  dev pane. Diff / File → open that pane → `phoneView = 'pane'`. New worktree → `NewWorktreeForm`
  rendered inside the sheet (replacing the action list until submit or cancel). Trash →
  existing `handleTrash` (confirm dialogs), sheet closed first.
- Pane view → back (header ‹, `aria-label="Back to list"`) → `phoneView = 'list'`; the list
  keeps its scroll position (it is the same element, only hidden with `hidden`, not
  unmounted). ⋯ on the pane header → `PaneMenu` (End session, Close pane); Close pane returns
  to the list. Only `activePaneId` renders in pane view; other open panes stay in `panes`.
- Deep links open in pane view. A tree refresh that drops `activePaneId` (session ended
  elsewhere) returns to the list.
- Desktop above 720px is exactly 01; resizing across the breakpoint switches layout without
  losing `panes` or `selected`.

### Components
- **PhoneList** (from `PhoneList.dc.html`): 56px header (brand, live/offline dot, "+ Project"
  → `AddProjectForm` as a full-screen sheet). Per project: a 32px group row (name, `N worktrees`
  muted mono, right-aligned "+ worktree" 44px target → sheet with the form open for that
  project). Per worktree a card (`--bg-panel`, border, radius 9px): header row ≥48px with name
  15px/600 and branch mono muted; right side: warning dot when dirty, `↑n` text when ahead,
  dev badge when `dev_app` (display only on the phone; the dev pane opens from the sheet), and
  a 44×44 ⋯ button; the whole header row is one tap target
  (`aria-label="Actions for <worktree>"`). Under it, session rows ≥46px: state dot, label,
  right-aligned `live`/`exited`/`missing`, chevron (`aria-label="Open session <label> in
  <worktree>"`). An empty worktree shows one accent row "+ Launch a session" (opens the sheet).
  Missing worktrees show the name, "missing", no sessions. The "Unassigned" group renders its
  sessions as one card. Bottom padding 40px plus `env(safe-area-inset-bottom)`.
- **WorktreeSheet** (from `PhoneActions.dc.html`): backdrop (`rgba(0,0,0,0.55)`, tap closes),
  sheet anchored bottom with 14px top radius, grabber, then: name 17px/600, `project ·
  branch` mono muted, `gitSummary` line in its tone. Sections with eyebrow labels: **Launch** —
  `LaunchMenu variant="buttons"` in a 3-column grid (first launcher primary); **Dev app** — when
  `dev_app`, a row that is itself a button opening the dev pane (`aria-label="Open dev app in
  <worktree>"`, text "running on :<port>" or "exited") with a separate Stop button at its right;
  otherwise a Start button (starts and opens the dev pane); nothing when the project has no
  `dev`; **Open** — Diff, File; **Worktree** — New worktree, Trash <name> in
  `--dead` with a `rgba(229,86,106,0.35)` border. Every control ≥44px. For a missing worktree
  only New worktree is enabled. `role="dialog"`, `aria-label="<worktree> actions"`, Escape
  closes.
- **TerminalPane on the phone** (from `PhoneTerminal.dc.html`): 56px header — 44×44 back
  button, label + `· <worktree>` mono 12.5px with the live dot, a second line `<project> ·
  <branch>` mono 10px muted, 44×44 ⋯. Body: the terminal. Below: **KeyBar**.
- **KeyBar** (52px, `--bg-panel`, top border, bottom padding `env(safe-area-inset-bottom)`):
  seven 44px-tall buttons — `esc`, `tab`, `ctrl`, ↑, ↓, ←, → (inline SVG arrows). `ctrl` is
  sticky: pressed state (accent border) until the next key, then released. Buttons use
  `onPointerDown` with `preventDefault()` so the soft keyboard keeps focus on the terminal.
- **keybar.ts**:
  ```ts
  keySequence('esc' | 'tab' | 'up' | 'down' | 'left' | 'right', applicationCursorKeys: boolean)
  // esc → '\x1b'; tab → '\t'; arrows → applicationCursorKeys ? '\x1bO' + 'A'|'B'|'D'|'C'
  //                                                      : '\x1b[' + 'A'|'B'|'D'|'C'
  withStickyCtrl(chunk: string, armed: boolean): { data: string; armed: boolean }
  // armed && chunk.length === 1 && /[a-zA-Z@\[\\\]^_?]/.test(chunk)
  //   → data = String.fromCharCode(chunk.toUpperCase().charCodeAt(0) & 0x1f), armed = false
  // armed && anything else → data = chunk, armed = false;  not armed → data = chunk
  ```
  `TerminalPane` reads `term.modes.applicationCursorKeysMode` for the arrow variant and routes
  both the key bar and `term.onData` through `withStickyCtrl` before `send()`.

### Cutover
- Remove 01's fallback branch and any `data-mobile-view` remnants.
- `agent_docs/code-map.md` web table: `App.tsx` (tree, selection, panes, phone routing),
  `tree-model.ts`, `components/Rail.tsx`, `ContextBar.tsx`, `LaunchMenu.tsx`, `EmptyStage.tsx`,
  `NewWorktreeForm.tsx`, `PaneMenu.tsx`, `PhoneList.tsx`, `WorktreeSheet.tsx`, `KeyBar.tsx`,
  `TerminalPane.tsx` / `DiffPane.tsx` / `MarkdownPane.tsx`, `usePanes.ts` / `useEvents.ts` /
  `pwa.ts`.
- Mark both sub-specs `status: done` (frontmatter and the README task table) and add a
  one-line pointer in `specs/backlog.md` under a new "Shell follow-ups" entry: file browser
  endpoint + pane, session titles.

### Test seam
As 01 (`App.test.tsx` mocks) with `useIsPhone` mocked to `true` for the phone cases.
`keybar.test.ts` is pure. `WorktreeSheet.test.tsx` renders with a fixture worktree and asserts
each button calls the handler it is given.

## Task decomposition
1. `keybar.ts` + `keybar.test.ts` — deps: none.
2. `KeyBar.tsx`; `TerminalPane` phone header + `keyBar` prop wired to `send()` and
   `withStickyCtrl` — deps: #1.
3. `PhoneList.tsx` + test; phone CSS — deps: none.
4. `WorktreeSheet.tsx` + test — deps: none.
5. `App.tsx` phone routing (list ↔ pane, sheet), remove the 01 fallback; phone cases in
   `App.test.tsx` — deps: #2, #3, #4.
6. Docs + backlog pointer + status flips — deps: #5.
7. Gate, then the walkthrough below — deps: all.

## Acceptance criteria
- [ ] #1: `keySequence` returns the CSI form when application cursor keys are off and the SS3
      form when on; `withStickyCtrl('c', true)` yields `'\x03'` and disarms; a non-letter
      passes through and disarms; unarmed chunks are untouched.
- [ ] #2: on the phone the pane header shows back, label, worktree, dot, ⋯; tapping esc sends
      `\x1b` through `send()`; ctrl shows pressed until the next key.
- [ ] #3: the list renders cards per worktree with sessions inside, no action buttons except
      the ⋯ header target; the empty card offers "Launch a session"; every tappable row is at
      least 44px tall (assert `min-height` classes/styles in the test or by computed style).
- [ ] #4: each sheet button calls its handler with the right worktree; Trash goes through
      `window.confirm`; the missing-worktree sheet enables only New worktree.
- [ ] #5: session tap → pane view; back → list with the same scroll element still mounted;
      Close pane → list; launch from the sheet → pane view; deep link → pane view; a refresh
      that removes the active session → list.
- [ ] #6: `agent_docs/code-map.md` lists every current `web/src` module and none of the deleted
      ones; sub-spec statuses are `done`; the backlog entry exists.
- [ ] Desktop behavior from 01 is unchanged (01's tests still pass).
- [ ] `make check` green.

## Out of scope
- Anything under "Not in this epic" in the README. Landscape phone layouts. iPad-specific
  layouts (a tablet gets the desktop layout above 720px).

## Risk hotspots touched
- **terminal-I/O** → engage `reviewer-security`: the key bar must only ever send the fixed
  sequences from `keySequence` plus what `term.onData` produced; sticky ctrl affects exactly one
  following chunk; nothing on the page can send into `/ws/term` without a user tap or keystroke.

## Context pointers
- `./design/PhoneList.dc.html`, `PhoneTerminal.dc.html`, `PhoneActions.dc.html` — every value
  comes from here.
- `web/src/components/TerminalPane.tsx` (after 01) — `send()` and `PaneMenu`.
- `web/src/App.tsx` (after 01) — the `phoneView` / `activePaneId` state to extend and the
  fallback branch to delete.
- `@xterm/xterm` typings in `web/node_modules/@xterm/xterm/typings/xterm.d.ts` —
  `Terminal.modes.applicationCursorKeysMode`.

## Verification
- gate: `make check`.
- verify-before-done, on the dev daemon with the scratch registry from the epic README (never
  the prod daemon), in the Browser pane at 375×812: list → tap a session → terminal; type `echo ok`; tap ↑ and see the shell recall
  `echo ok`; tap ctrl then `c` and see the prompt reset; back; open the sheet; launch `shell`;
  start and stop the dev app; open diff and file; create then trash a worktree. Then at 1440
  confirm nothing on the desktop changed. Report with screenshots.
- **Acceptance step for Davis (not the build run):** the same list → terminal → key bar loop
  from the iPhone over Tailscale against the prod daemon after deploy, recorded in the PR
  description as done or not done.
