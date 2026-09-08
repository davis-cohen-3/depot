<!-- T3 epic index — shared context + ordered task list. One run builds ONE sub-spec;
     the epic is never built in a single run. Sub-specs link back here, never restate. -->
# Epic: shell rebuild — one list, one stage, one phone flow

**Why:** the web shell is three eras stacked on each other and the last one was never
finished. The July 12–13 shell, a July 19–20 port of a Claude Design mockup as a second CSS layer,
and the August 4 control-plane cutover that renamed `workspace` → `worktree` in the components
but not in the stylesheet. Today ten class names the components use have no CSS (every
`dashboard-worktree*` class among them), fourteen selectors are dead, thirty-one are defined
twice, `App.tsx` runs two navigation state machines (`mainSurface` for desktop, `mobileView`
for the phone), every worktree action exists twice (icon glyphs on each rail row and buttons in
the overview), and sessions are labelled by raw tmux ids. The backend underneath it passed a
full audit (`specs/backend-audit-2026-09-08.md`). Davis chose "rebuild the shell on the kept
pieces" on 2026-09-08 and approved the static mockups in `./design/`.

**Exit criterion:** the daily loop — see the tree, launch, attach, create and trash worktrees,
start and stop dev apps, read a diff — works from the desktop and from the phone with one
navigation model, and nothing from the old `Dashboard` / `WorktreeOverview` / `Tree` /
`styles.css` remains.

## Shared context (linked ONCE here; sub-specs point back, never restate)
- `./design/` — the **approved layout**: `Main.dc.html` (desktop 1440×900),
  `PhoneList.dc.html`, `PhoneTerminal.dc.html`, `PhoneActions.dc.html` (390×844), and
  `canvas.json`. They are plain HTML with inline styles: lift values from them, never from
  memory. Render any of them locally with
  `"/Applications/Google Chrome.app/Contents/MacOS/Google Chrome" --headless=new --disable-gpu --hide-scrollbars --window-size=1440,900 --screenshot=out.png file://$PWD/specs/shell-rebuild/design/Main.dc.html`.
  The same four screens live on the editable canvas at
  https://claude.ai/code/artifact/c9b81a64-a602-4b3f-939b-ac63c9e1b573 (needs a claude.ai
  login; the committed files are the source of truth for a build run).
- `./thoughts.md` — the decision thread behind this epic (dated DECISION entries).
- `specs/backend-audit-2026-09-08.md` — the backend the shell sits on: requirement matrix,
  the dependency map of the daemon's logic units, and defects D1–D4 (fixed separately on
  `fix/audit-d1-d4`; none change the wire contract this shell consumes).
- `agent_docs/architecture.md` — "Canonical surface": the routes and sockets the shell uses
  (`/api/tree`, `/api/sessions`, `/api/worktrees…`, `/api/dev-apps…`, `/ws/events`,
  `/ws/term/{target}`). Nothing in this epic changes them.
- `web/src/api.ts` + `web/src/api-types.ts` — the typed client and the generated contract.
  Unchanged; every new component consumes these types.
- **Kept modules** (they work and are tested): `web/src/api.ts`, `web/src/api-types.ts`,
  `web/src/usePanes.ts`, `web/src/useEvents.ts`, `web/src/pwa.ts`, `web/src/deeplink.ts`,
  `web/src/markdown.ts`, `web/src/components/TerminalPane.tsx`, `DiffPane.tsx`,
  `MarkdownPane.tsx`, `AddProjectForm.tsx`, plus their tests.
- **Deleted modules:** `web/src/components/Dashboard.tsx`, `WorktreeOverview.tsx`, `Tree.tsx`,
  `LaunchForm.tsx`, `web/src/sessionTitle.ts`, `web/src/Tree.test.tsx`, and all of
  `web/src/styles.css` (replaced, not edited).
- `web/src/App.test.tsx` — the frontend test seam to mirror: `vi.hoisted` mocks of `./api.ts`
  and `./useEvents.ts`, `TerminalPane`/`DiffPane`/`MarkdownPane` stubbed, `@testing-library/react`
  queries by `aria-label` and text, `window.confirm` stubbed with `vi.spyOn`.
- `tests/test_daemon_tmux.py` + `tests/test_daemon_term_ws.py` — the backend seam for the one
  daemon change in this epic (viewer sessions hide the tmux status bar).
- `agent_docs/testing.md` — the gate and the real-acceptance rule.
- **Scratch registry recipe** (both sub-specs verify against it; never against the prod
  daemon on port 33768 or the `depot` tmux socket):
  ```bash
  S=$(mktemp -d); mkdir -p "$S/state" "$S/worktrees" "$S/wt-two"
  git init -q --bare "$S/origin.git"; git -C "$S/origin.git" symbolic-ref HEAD refs/heads/main
  for r in repo two; do git clone -q "$S/origin.git" "$S/$r"; done
  ( cd "$S/repo" && git checkout -q -b main && echo hi > README.md && git add . \
    && git -c user.name=t -c user.email=t@t commit -qm init && git push -q -u origin main )
  git -C "$S/two" fetch -q && git -C "$S/two" checkout -q main
  git -C "$S/repo" worktree add -q "$S/worktrees/alpha" -b feat/alpha origin/main
  git -C "$S/repo" worktree add -q "$S/worktrees/gamma" -b feat/gamma origin/main
  git -C "$S/two" worktree add -q "$S/wt-two/cape-town" -b davis/cape-town origin/main
  echo wip > "$S/worktrees/gamma/notes.md"
  cat > "$S/projects.yaml" <<EOF
  launchers:
    shell:   {launch: zsh, kind: terminal}
    sleeper: {launch: sleep 3000, provider: fake, kind: agent}
    claude:  {launch: claude, provider: claude, kind: agent}
  projects:
    smoke-screen: {repo: $S/repo, worktree_root: $S/worktrees, dev_cmd: python3 -m http.server \$DEPOT_PORT, single_instance: true}
    melting-v2:   {repo: $S/two,  worktree_root: $S/wt-two,    dev_cmd: python3 -m http.server \$DEPOT_PORT, single_instance: false}
  EOF
  DEPOT_ENV=dev DEPOT_STATE_DIR="$S/state" DEPOT_CONFIG_PATH="$S/projects.yaml" uv run python -m depot.daemon
  # serves the built web/dist on http://127.0.0.1:33769 — run `cd web && npm run build` first.
  # tear down: stop the daemon, then `tmux -L depot-dev kill-server`.
  ```

## Tasks (ordered; each is ONE build run)
| #  | Sub-spec | Deps | Hotspots | Status |
|----|----------|------|----------|--------|
| 01 | [desktop shell: rail, context bar, stage, styles, session naming](./01-desktop-shell.md) | — | terminal-I/O, frontend-state | ready |
| 02 | [phone: list, terminal with key bar, actions sheet; cutover](./02-phone-and-cutover.md) | 01 | terminal-I/O | ready |

## Sequencing & integration
Two build runs, 01 → 02, each on its own branch and PR (`shell-rebuild/01-desktop-shell`,
`shell-rebuild/02-phone-and-cutover`; the SessionStart hook binds `specs/<branch>.md`). Each is
independently mergeable: 01 replaces the desktop shell and keeps the phone *usable* through a
two-state fallback (the rail with the context bar stacked above it ↔ one full-screen pane) so
launch, dev, diff, file, and trash stay reachable from the phone between the runs; 02 replaces
that fallback with the approved phone screens, then updates the docs and records the real
walkthrough. 01 is the larger run: its task order is the checkpoint order, and a builder that
nears its context limit hands off with the `handoff` skill rather than cutting scope. Rebase each branch onto `main` after `fix/audit-d1-d4` merges: that branch
touches `src/depot/daemon/tmux.py`, and 01 makes a two-line change in the same file
(`new_viewer_session`). No `/api/*` model changes are expected, so `make contract-sync` should
never be needed; if the gate's `contract-check` fails, stop and report rather than regenerate.

## Epic-level decisions (settled; sub-specs inherit, don't re-litigate)
- **Rebuild, not patch.** New `App.tsx`, new components, new stylesheet; the kept modules are
  reused as they are (header restyle only for the panes).
- **Home is the list.** No dashboard screen. Desktop: a left rail (projects → worktrees →
  sessions) and a stage. Phone: a card list. The stage with no open pane shows the selected
  worktree's launch buttons, or "Select a worktree" when nothing is selected.
- **One navigation model.** Select a worktree; open sessions as panes. Desktop shows up to
  three panes side by side. Phone shows one pane full-screen and goes back to the list. The
  `mainSurface` / `mobileView` pair is deleted.
- **Every worktree action lives in one place**: the context bar on desktop (Launch ▾, Start dev /
  Stop dev, Diff, File, ⋯ → New worktree, Trash), the ⋯ sheet on the phone. Rail rows and cards
  carry no action buttons. The dev-app port badge is the one exception: it opens the dev pane.
- **Session naming**: by launcher (falling back to `kind`), with an ordinal only when a
  worktree has two or more of the same launcher, in `created_at` order — `claude`, `shell`,
  `claude 1`, `claude 2`. No titles, no backend change. Unassigned sessions (no project or
  worktree on the row) are labelled `<launcher> · <tmux_session>`.
- **Vocabulary**: `open` = showing in a pane (desktop rows only); `live` / `exited` / `missing` =
  the daemon's `state`. Colors: live → accent, exited → muted, missing → dead.
- **Pane rules**: cap stays 3. A row click always shows its session (evicting the oldest pane
  when full) — never toggles it closed. Closing a pane never ends the session; **End session**
  lives in the terminal pane's ⋯ menu and asks for confirmation. The tmux status bar is hidden
  in viewer sessions (`status off`, set by the daemon when it creates `view-*`).
- **Phone key bar**: esc, tab, ctrl (sticky for one key), ↑ ↓ ← →, above the keyboard.
  Client-only; sends through the pane's own socket helper.
- **Fonts self-hosted**: `@fontsource/ibm-plex-sans` and `@fontsource/ibm-plex-mono`
  (400/500/600), imported in `main.tsx`. No external font requests: the shell is served on a
  tailnet and cached by the service worker.
- **Dialogs stay `window.confirm`** for close-session, trash, allow-dirty, and single-instance
  swaps. A custom modal system is not part of this epic.
- **Persisted client state**: `depot.panes.v1` (as today) and a new `depot.selected.v1`
  (`{project, worktree}`), both validated against the first live tree before use.
- **Breakpoint**: phone layout at `max-width: 720px` (as today); desktop above it, with a 260px
  rail between 721px and 980px and a 300px rail above.
- **Not in this epic**: a file browser (the daemon has no directory listing; the file pane keeps
  a typed path), session titles or renames, notifications, PR status, custom dialogs, any
  `/api/*` change, and any change to how often the tree is refetched (that is D4's job).

## Binding a build run to a sub-spec
Each run sets its pointer to the specific sub-spec, not this index:
`make work SPEC=specs/shell-rebuild/01-desktop-shell.md` (see ../README.md).
