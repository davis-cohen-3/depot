# thoughts — shell rebuild

Planning thread for `specs/shell-rebuild/`. One chronological number line; the spec is the
resolved conclusion of these entries and is not restated here. Not read by the build.

## Assessment (2026-09-08, Davis + Claude, this session)

1. CONSTRAINT — Davis: "all I care about is the backend"; the UI "is terrible". The backend
   audit (`specs/backend-audit-2026-09-08.md`) found R1–R9 met; the UI complaint stood on its
   own and had to be characterized, not assumed.
2. RESEARCH — `git log -- web/src`: shell built 2026-07-12/13 (tasks 06–10); a Claude Design
   mockup ("terminal-first cockpit", commit `0605c63`) ported onto it 2026-07-19/20 as a second
   CSS layer (`094dd02`); the control-plane cutover `5d2f421` (2026-08-04) deleted 2,524 lines
   and renamed `workspace` → `worktree` in TSX only; last touch 2026-08-13. The mockup was
   removed in `2aaf005` and recovered from `2aaf005^` for this assessment.
3. RESEARCH — class audit: 10 TSX class names unstyled (`dashboard-worktree*`, `session-link`,
   `launch-note`, `diff-pane`, `diff-body`, `md-pane`), 14 dead CSS classes, 31 selectors
   defined twice. Two navigation state machines in `App.tsx`. Sessions labelled by tmux id.
   Verified live with 3 projects / 7 worktrees / 6 sessions / 2 dev apps at 1440 and 375px.
4. INSIGHT — the recovered mockup's information architecture (objectives, setup status,
   "needs attention") belongs to the cancelled workspace-memory product; its visual language
   (IBM Plex, near-black, teal) is fine and is what the current tokens already encode.
5. QUESTION — patch, rebuild, or drop the web shell (SSH + tmux from the phone plus a CLI)?
6. DECISION (Davis, 2026-09-08) — **rebuild the shell on the kept pieces** (`api.ts`, generated
   types, `TerminalPane`, `DiffPane`, `MarkdownPane`, `usePanes`, `useEvents`, `pwa.ts`).
   Patch lost: it leaves two navigation models. Drop lost: it reverses the July web-first
   decision and loses diff/file views. Closes 5.

## Design pass (2026-09-08)

7. DECISION (Davis) — static mockups, not a clickable prototype, to approve the layout.
8. DECISION — aesthetic is settled by the existing system; the mockups lift exact values from
   `web/src/styles.css`'s cockpit layer (tokens, radii, row heights, button paddings). No new
   visual language.
9. DECISION — home is the list; the dashboard screen is gone; the empty stage shows the
   selected worktree's launch buttons.
10. DECISION — one navigation model: select a worktree, open sessions as panes; desktop up to
    three side by side; phone one full-screen pane with back to the list.
11. DECISION — every worktree action in one place: desktop context bar; phone ⋯ sheet. Rows and
    cards carry no action buttons; the dev port badge (opens the dev pane) is the one exception.
12. DECISION — sessions named by launcher (`kind` fallback) with an ordinal only for duplicates
    within a worktree, `created_at` order. No titles, no backend change. Rejected: user titles
    (needs a store column and an API change for a cosmetic gain).
13. DECISION — vocabulary: `open` = in a pane (desktop rows), `live`/`exited`/`missing` = daemon
    state. Row click always shows the session (evicting when full); closing a pane never ends
    the session; End session lives in the pane's ⋯ menu.
14. DECISION — the tmux status bar is hidden in viewer sessions (`status off` when the daemon
    creates `view-*`): the only backend line in this epic.
15. DECISION — phone key bar (esc, tab, ctrl sticky for one key, arrows) because mobile Safari
    offers none of them; client-only; sends through the pane's own socket helper, arrow
    variant from `term.modes.applicationCursorKeysMode`.
16. DECISION — fonts self-hosted via `@fontsource` (tailnet + service worker; no external
    requests). The current stylesheet names IBM Plex but never loads it.
17. DECISION — dialogs stay `window.confirm`; no modal system in this epic.
18. DECISION — the file pane keeps a typed path: the daemon has no directory-listing endpoint,
    and adding one is an API change outside this epic (backlog).
19. DECISION — two build runs: 01 desktop shell (with a two-state phone fallback so the phone
    never regresses between runs), 02 phone screens + cutover. Three runs rejected: a
    "cutover only" run is too thin; one run rejected: too large for one context.
20. DECISION — no dependency on `fix/audit-d1-d4` except a rebase before ship (both touch
    `src/depot/daemon/tmux.py`); D1's `exited` launch state is already rendered by the
    vocabulary in 13, and D4 is server-side only.
21. DECISION (Davis, 2026-09-08) — the four artboards and their notes approved ("looks right");
    write the spec. Closes the design pass.
