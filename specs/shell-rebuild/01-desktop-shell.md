<!-- Sub-spec of specs/shell-rebuild/ (T3, task 01). NARROWER than a standalone T2: shared
     context lives in ./README.md — link to it, don't restate. One build run executes this file. -->
---
status: ready
tier: T3
hotspots: [terminal-I/O, frontend-state]
---

# 01 · Desktop shell: rail, context bar, stage, stylesheet, session naming

> Part of the [shell rebuild](./README.md) epic — read the epic's **Shared context** and
> **Epic-level decisions** first; this sub-spec assumes them and does not repeat them.
> The layout to build is `./design/Main.dc.html`. Render it before writing a line of CSS.

## Goal
Replace the desktop shell with the approved one-list-one-stage layout, built on the kept
modules, with the old components and stylesheet deleted. After this run the desktop daily loop
works end to end, the phone stays usable through a two-state fallback, and `make check` is green.

## Approach & design (resolved — execute, don't re-decide)

### Files
New:
- `web/src/tree-model.ts` — pure helpers over the `Tree` type: `sessionLabels(sessions)`,
  `paneTitle(kind, label, worktree)`, `findWorktree(tree, project, name)`,
  `findSession(tree, id)`, `allSessions(tree)`, `gitSummary(worktree)`.
- `web/src/useIsPhone.ts` — `matchMedia('(max-width: 720px)')` hook; the only place the
  breakpoint is read from JS. Returns `false` when `window.matchMedia` is not a function
  (jsdom), and tests mock the module rather than `matchMedia`.
- `web/src/components/Rail.tsx` — projects → worktrees → sessions (desktop rail; also the phone
  fallback list in this run).
- `web/src/components/ContextBar.tsx` — the selected worktree's header and actions.
- `web/src/components/LaunchMenu.tsx` — launcher dropdown (context bar) and launcher button row
  (empty stage) from one component with a `variant: 'menu' | 'buttons'` prop.
- `web/src/components/EmptyStage.tsx` — the stage when no pane is open.
- `web/src/components/NewWorktreeForm.tsx` — branch + optional base, shown as a popover under
  the ⋯ menu.
- `web/src/components/PaneMenu.tsx` — the ⋯ menu used by `TerminalPane` (End session, Close pane).
- `web/src/styles.css` — rewritten from scratch (target under 600 lines).
- Tests: `web/src/tree-model.test.ts`, `web/src/components/Rail.test.tsx`,
  `web/src/components/ContextBar.test.tsx`, and a rewritten `web/src/App.test.tsx`.

Changed:
- `web/src/App.tsx` — rewritten (state model below).
- `web/src/main.tsx` — import `@fontsource/ibm-plex-sans/{400,500,600}.css` and
  `@fontsource/ibm-plex-mono/{400,500,600}.css` before `./styles.css`.
- `web/package.json` — add the two `@fontsource` packages (5.x) as dependencies via
  `npm install`, and commit the updated `package-lock.json` (`make deploy` runs `npm ci`).
- `web/src/usePanes.ts` — drop `toggle` and `open`; keep `openEvicting` (renamed `open`),
  `close`, `replace`, `restorePanes`. Update `usePanes.test.ts` accordingly.
- `web/src/components/TerminalPane.tsx` — add `onEndSession?: () => void` and render
  `PaneMenu` in the header; extract the socket write into a `send(bytes)` helper (02 reuses it
  for the key bar); header markup per the mockup.
- `web/src/components/DiffPane.tsx`, `MarkdownPane.tsx` — header markup only (status/title/
  refresh/close per the mockup); behavior unchanged.
- `src/depot/daemon/tmux.py::new_viewer_session` — append `";", "set-option", "-t", name,
  "status", "off"` to the same `new-session` invocation so a viewer never shows the tmux status
  bar. Test in `tests/test_daemon_tmux.py`: after `new_viewer_session`, `show-options -t <viewer>
  -v status` is `off` and the base session's `status` is unchanged.

Deleted: `Dashboard.tsx`, `WorktreeOverview.tsx`, `Tree.tsx`, `LaunchForm.tsx`,
`sessionTitle.ts`, `Tree.test.tsx`. Grep for their imports afterwards; none may remain.

### Tokens (from `Main.dc.html`; identical to the former cockpit layer, now the only layer)
`--bg #0a0b0d · --bg-panel #111318 · --bg-raised #15171d · --bg-input #0d0f13 · --fg #e7e9ec ·
--fg-dim #9aa0a8 · --fg-muted #5f6570 · --accent #3ecfb2 · --accent-strong #5ae0c4 ·
--accent-ink #06120f · --border rgba(255,255,255,0.09) · --border-strong rgba(255,255,255,0.15)
· --live #3ecfb2 · --warning #e2a347 · --dead #e5566a · --pane-bg #08090b · --grid-gap #262a31 ·
--mono 'IBM Plex Mono' · --sans 'IBM Plex Sans'`. Body: `13px/1.5 var(--sans)`.
Control values: worktree row `min-height 34px, padding 4px 8px, radius 7px`, selected row
`background --bg-raised, border --border-strong`; session row `min-height 31px, padding 5px 7px,
radius 7px, 11.5px mono`, open row `background rgba(62,207,178,0.08), border
rgba(62,207,178,0.2)`; state dot 7px; dev badge `2px 6px, 10px mono, accent on
rgba(62,207,178,0.06), border rgba(62,207,178,0.22), radius 5px`; rail and context bar 54px;
pane header 39px on `--bg-panel`; primary button `8px 13px, radius 7px, weight 650, --accent on
--accent-ink`; quiet button `6px 10px, border --border-strong, radius 7px, --fg-dim`; stage
grid `gap 1px` on `--grid-gap`, `repeat(N, minmax(0, 1fr))` for N open panes. `color-scheme:
dark`; focus ring `2px solid var(--accent)`; `prefers-reduced-motion` disables transitions.

### `tree-model.ts`
```ts
export function sessionLabels(sessions: SessionNode[]): Map<string, string>
// key = session.launcher || session.kind; group by key; sort each group by created_at then id;
// label = group.length > 1 ? `${key} ${i + 1}` : key. Applies per worktree.
export function unassignedLabel(s: SessionNode): string   // `${launcher||kind} · ${tmux_session}`
export function paneTitle(kind: 'terminal'|'dev'|'diff'|'markdown', label: string, worktree: string)
// terminal → `${label} · ${worktree}`; dev → `dev · ${worktree}`; diff → `diff · ${worktree}`;
// markdown → `file · ${worktree}`
export function gitSummary(w: WorktreeNode): { text: string; tone: 'ok'|'warning'|'muted' }
// missing → ('checkout missing','muted'); dirty → ('uncommitted changes','warning');
// else ('clean','ok'); append ` · ↑${ahead}` / ` · ↓${behind}` when nonzero
```

### App state (one model, no parallel machines)
```ts
tree: Tree | null; error: string | null;
selected: {project: string; worktree: string} | null;   // persisted depot.selected.v1
panes (usePanes): Pane[]  // persisted depot.panes.v1 (unchanged format)
phoneView: 'list' | 'pane';  activePaneId: string | null;   // only read when useIsPhone()
menus: 'launch' | 'more' | null; creatingWorktree: string | null; addingProject: boolean;
```
Rules:
- Clicking a worktree row → `selected = that worktree`. Clicking a session row → `open` its pane
  (evicting the oldest when three are open), `selected = its worktree`, `activePaneId = it`.
  Clicking the dev badge → open the dev pane (`kind: 'terminal', session: dev_app.session,
  title: paneTitle('dev', …)`) and select the worktree.
- Launch (menu or empty-stage button) → `launchSession(project, worktree, launcher)` → `open`
  its terminal pane (evicting when full; title = `${launcher} · ${worktree}` until the tree
  refresh lands, then the `sessionLabels` title) → `refresh()`.
- Start dev → existing `handleStartDev` logic verbatim (single-instance confirm, already-running
  refresh) → opens the dev pane. Stop dev → existing `handleStopDev`.
- Trash → existing `handleTrash` verbatim (confirm, dirty → allow-dirty confirm, dev-running
  message). On success close that worktree's panes and clear `selected` if it pointed there.
- End session (pane ⋯) → `window.confirm('End this session? Its tmux process will be killed.')`
  → `closeSession(id)` → close the pane → `refresh()`. Close pane (×) → `close(id)` only.
- Deep link `/session/<id>`: unchanged (`deeplink.ts` + one-shot open with eviction) and it
  also selects the session's worktree.
- Hydration: on the first tree, restore panes with `restorePanes(...)` (unchanged) and restore
  `selected` only if `findWorktree` resolves it; otherwise `null`.
- Events: `useEvents(refresh)` unchanged. `status === 'offline'` renders the rail header's live
  dot in `--dead` with the text "offline" and a "Reconnect" quiet button (calls
  `events.reconnect()` then `refresh()`).
- Errors: a dismissible strip at the top of the stage (`role="alert"`), replacing the old
  sidebar `<p class="error">`.
- Update banner (`updateReady`): unchanged behavior, restyled.

### Components
- **Rail** (`aside`, 300px, `--bg-input`, right border): header 54px with the brand square +
  "DEPOT", a live dot with the text "live"/"offline", and a quiet "+ Project" button. Then per
  project a group: project row (name, right-aligned "+ worktree" in muted mono that opens
  `NewWorktreeForm` for that project), worktree rows (name 550 weight, branch mono muted,
  right side: warning dot when dirty, `↑n` when ahead, dev badge when `dev_app`), and under
  each worktree its session rows inside a container with `margin-left 14px; padding-left 8px;
  border-left 1px solid var(--border)` (the process spine): state dot, label, right-aligned
  `open` / `live` / `exited` / `missing`. Missing worktrees render the name and "missing" in
  muted mono and no dev badge. An "Unassigned" group renders `tree.unassigned_sessions` with
  `unassignedLabel`. No row carries any other button. Long names truncate with ellipsis.
  `aria-label`s: `Select worktree <name>`, `Open session <label> in <worktree>`,
  `Open dev app in <worktree>`, `New worktree in <project>`, `Add project`.
- **ContextBar** (54px, `rgba(13,15,19,0.96)`): left, eyebrow `<PROJECT> / <WORKTREE>` (mono
  10.5px uppercase, letter-spacing 0.09em) over a mono line: branch, `gitSummary` text in its
  tone, and `dev app on :<port>` / `dev app exited` when `dev_app`. Right: primary
  **Launch ▾** (`LaunchMenu variant="menu"`; disabled with title "no launchers configured" when
  `tree.launchers` is empty), **Start dev** (only when the project's `dev` is true and no
  `dev_app`) or **Stop dev** (when `dev_app`), **Diff** (active style when its pane is open),
  **File**, **⋯** (menu: `New worktree in <project>`, `Trash <worktree>` in `--dead`). When
  `worktree.missing`, every action except ⋯ → New worktree is disabled.
- **LaunchMenu**: items = `tree.launchers` sorted by name, each showing name, optional provider,
  and kind in muted mono; click launches immediately. `variant="buttons"` renders the same
  items as quiet buttons (the first one primary) for `EmptyStage`.
- **EmptyStage**: with a selection — eyebrow `<project> / <worktree>`, heading "Launch a
  session", `LaunchMenu variant="buttons"`, and the muted hint "or open one from the rail";
  with a selected worktree that is `missing` — the eyebrow and "checkout missing", no buttons;
  with no selection — "Select a worktree" centered in muted text. Never shown while any pane is
  open.
- **PaneGrid** (kept): `data-count` drives `grid-template-columns: repeat(N, minmax(0, 1fr))`.
- **TerminalPane** header: status dot (live pulse / reconnecting warning / offline dead), title
  mono 11px, spacer, `PaneMenu` (⋯: End session — only when `onEndSession` is given, so dev
  panes get Close pane only), close ×. Terminal body unchanged.
- **NewWorktreeForm**: `branch` (required, placeholder `feat/thing`) and `base` (optional,
  placeholder `origin/main`); submit calls `createWorktree(project, branch, base?)` — extend the
  `api.ts` function with an optional `base` argument that is only sent when non-empty. On
  success `refresh()` and select the new worktree (its name is `branch.split('/').pop()`). The
  request can take minutes (setup hook): keep the form open with a "Creating…" disabled state
  until it resolves.
- **AddProjectForm** (kept): opens from the rail header as a sheet over the rail; unchanged
  fields and behavior.

### Phone fallback (this run only; 02 replaces it)
Below 720px: the rail fills the screen, and when a worktree is selected the context bar is
rendered above the rail with its actions wrapping onto a second line (plain, not pretty — 02
replaces it). `phoneView === 'pane'` hides both and shows `activePaneId`'s pane full-screen
with a 52px header holding a back button (`aria-label="Back to list"`) that sets
`phoneView = 'list'`. Opening any pane (from the rail, the context bar, or a launch) sets
`phoneView = 'pane'`. Deep links open in the pane view. Nothing the phone can do today becomes
unreachable in this run.

### Test seam
Mirror `App.test.tsx`'s existing pattern (hoisted `vi.mock('./api.ts')`, mocked `useEvents`,
stubbed panes). Add `vi.mock('./useIsPhone.ts', () => ({ useIsPhone: () => phone.value }))` so
tests flip the layout. `tree-model.test.ts` is pure. `Rail.test.tsx` and
`ContextBar.test.tsx` render the components with a fixture tree and assert on `aria-label`s.

## Task decomposition
1. `tree-model.ts` + tests; `useIsPhone.ts` — deps: none.
2. Fonts + new `styles.css` tokens and primitives (buttons, rows, dots, badges, pane header);
   `main.tsx` imports — deps: none.
3. `Rail.tsx` + `Rail.test.tsx` — deps: #1, #2.
4. `ContextBar.tsx`, `LaunchMenu.tsx`, `EmptyStage.tsx`, `NewWorktreeForm.tsx` (+ `api.ts`
   optional `base`) + tests — deps: #1, #2.
5. `PaneMenu.tsx`; `TerminalPane`/`DiffPane`/`MarkdownPane` header restyle and `send()`
   extraction; `usePanes` API trim + tests — deps: #2.
6. `App.tsx` rewrite on the state model above, including the phone fallback; rewrite
   `App.test.tsx` — deps: #3, #4, #5.
7. Delete the old components, `sessionTitle.ts`, `Tree.test.tsx`; grep for stale imports and
   stale class names (`grep -o 'className="[^"]*"' web/src -r` vs the selectors in
   `styles.css`: every class used must be defined) — deps: #6.
8. `tmux.new_viewer_session` `status off` + test — deps: none.
9. Gate, then the walkthrough below — deps: all.

## Acceptance criteria
- [ ] #1: `sessionLabels` yields `claude` / `shell` for singletons and `claude 1`, `claude 2` in
      `created_at` order for duplicates; `kind` is the fallback key; `unassignedLabel` includes the
      tmux name.
- [ ] #3: the rail renders projects → worktrees → sessions with no per-row action buttons
      (assert `within(row).queryAllByRole('button')` is exactly the row's own link and, for a
      worktree with a dev app, the badge); open/live/exited/missing labels and dots match the
      vocabulary; a missing worktree shows "missing".
- [ ] #4: selecting a worktree shows its context bar; Launch sends `{project, worktree,
      launcher}` only and opens the terminal pane; Start/Stop dev, Diff, File, New worktree
      (with and without `base`), and Trash (all three conflict shapes) call only the existing
      `api.ts` functions; a missing worktree disables everything but New worktree.
- [ ] #5: End session confirms, calls `closeSession`, and removes the pane; Close pane removes
      the pane and never calls `closeSession`; dev panes offer no End session.
- [ ] #6: a session-row click always shows its session, evicting the oldest of three; the
      deep link still opens and selects; `depot.selected.v1` round-trips and is dropped when the
      worktree is gone; events offline shows the reconnect control; the empty stage shows the
      selected worktree's launcher buttons.
- [ ] #7: no import of a deleted module remains and every `className` in `web/src` resolves to a
      selector in `styles.css` (the check in task 7 prints nothing).
- [ ] #8: a viewer session has `status off`; the base session does not; `test_daemon_term_ws`
      still passes.
- [ ] Phone fallback: at 375px the rail fills the screen, opening a session shows it full-screen
      with a working back button, typing reaches the shell.
- [ ] `make check` green.

## Out of scope
- The phone card list, actions sheet, and key bar (task 02). Docs updates (task 02).
- Anything listed under "Not in this epic" in the README.

## Risk hotspots touched
- **terminal-I/O** → engage `reviewer-security` on the diff: the `send()` extraction in
  `TerminalPane` must still send only what `term.onData` produced, the `/ws/term` target must
  still come from the tree (`tmux_session` / `dev_app.session`) and never from user text, and
  the `tmux.py` change must stay inside the one `new_viewer_session` invocation (no new tmux
  call sites).
- **frontend-state** → restored panes and the restored selection are validated against the
  first live tree before they render; a stale `depot.selected.v1` must never paint another
  worktree's context bar.

## Context pointers
- `./design/Main.dc.html` — every value above comes from here.
- `web/src/App.tsx` (current) — carry over `handleStartDev`, `handleTrash`, `handleAddProject`,
  the deep-link effect, and the hydration effect; everything else is replaced.
- `web/src/App.test.tsx` — the mock pattern to keep; the tests for trash conflicts, deep links,
  offline reconnect, refresh, and project registration carry over with new selectors.
- `src/depot/daemon/tmux.py::new_viewer_session` and `ensure_server` — the `;`-chained
  invocation shape to copy.

## Verification
- gate: `make check` (backend + web suites).
- verify-before-done, on a dev daemon with the scratch registry from the epic README (never
  the prod daemon), in the Browser pane at desktop width: select a worktree; launch a session from the
  context bar and see its pane; launch a second of the same launcher and see `… 1` / `… 2` in
  the rail; open diff and file; start and stop the dev app and open its pane from the badge;
  create a worktree (with a base) and trash it through the dirty confirm; End session from the
  pane menu; confirm no tmux status bar inside any pane. Then at 375px: the fallback list, open
  a session, type `echo ok`, go back. Report what was seen, with screenshots.
