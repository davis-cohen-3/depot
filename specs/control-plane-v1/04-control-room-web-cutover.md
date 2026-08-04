<!-- Sub-spec of ./README.md. One build run; depends on 01, 02, and 03. -->
---
status: ready
tier: T3
hotspots: [frontend-state, terminal-I/O]
---

# 04 · Cut the web UI over to the operational control room

> Part of the [Depot control-plane V1](./README.md) epic. **Depends on [01](./01-session-state-and-tree.md),
> [02](./02-opaque-launchers-and-tmux.md), and [03](./03-worktrees-files-and-dev-apps.md)**.

## Goal

Make the UI communicate the approved product boundary: projects contain Git worktrees; worktrees
contain files, Git state, dev applications, and many persistent sessions. Remove the workflow-system
feel and keep terminal attachment usable on desktop and phone.

## Approach

1. Update API types and tree rendering from `workspace/chats` to `worktree/sessions` in user-facing
   labels and new code. The selected-worktree surface must not receive or branch on
   `memoryInitialized`, `workspace_id`, setup status, archive state, provider executable status, or
   classifier state.
2. Remove the initialize-memory screen, title/objective form, checkpoint form, ledger, history
   projection, and validation badge. Selecting an ordinary worktree always opens the control-room
   view.
3. Keep and compose the useful panes: terminal session, dev terminal, Git diff, and confined
   Markdown/plaintext file view. Add optional quick links for familiar `.workspace` files only when
   they exist; absence is a normal empty state.
4. Replace profile readiness/provider availability UI with a simple launcher picker showing the
   configured launcher name, optional provider label, and kind. Launch submits project, worktree,
   and launcher only; the first terminal view opens after the daemon returns the session.
5. Keep explicit worktree controls that remain in V1: create from branch/base, start/stop dev app,
   open diff/file, launch session, close session, and confirmed trash. Remove PR and archive buttons.
6. Preserve phone tree-or-single-pane navigation and the existing pane persistence/reconnect
   safety. Opening the PWA or refreshing the tree must never launch a process or reload the page
   automatically.

## Task decomposition

1. Update `web/src/api.ts` types and request functions to the V1 contract — depends on 01–03.
2. Replace `WorkspaceOverview` with a selected-worktree control-room component — depends on #1.
3. Update `Dashboard`, `Tree`, launcher form, panes, and app state — depends on #2.
4. Remove memory/PR/archive/setup UI paths and update frontend tests — depends on #3.

## Acceptance criteria

- [ ] Selecting a worktree without `.workspace/` opens a usable control-room view; no initialization
      prompt or 409 is shown.
- [ ] The tree shows Git state, sessions, dev-app state, and safe actions. It does not show memory
      readiness, objectives, checkpoints, archive flags, PR badges, provider executable readiness,
      or classifier badges.
- [ ] Two sessions in one worktree appear independently and each opens the correct terminal pane.
- [ ] Launching from the UI sends no prompt field and produces no automatic keystroke; the terminal
      is the only conversation surface.
- [ ] Diff and Markdown panes retain refresh, confinement errors, and optional `.workspace` file
      rendering without assuming a fixed filename or heading schema.
- [ ] Create, dev start/stop, close, and confirmed trash controls call only the V1 endpoints.
- [ ] On a phone-sized viewport, a user can browse the tree, select a worktree, open a session, and
      type into the terminal over the real WebSocket.
- [ ] Frontend tests pass and `make check` is green.

## Out of scope

- New visual brand or broad layout redesign.
- Provider-specific status, notifications, quick reply, workflow buttons, PR forms, archive UI,
  semantic memory editing, or file editing.

## Risk hotspots touched

- **frontend-state:** selection changes must not paint stale memory/setup responses into another
  worktree; deleting the old state is preferred to retaining stale compatibility state.
- **terminal-I/O:** restored panes must be validated against the first live tree and never attach to
  an unowned target.

## Context pointers

- `web/src/App.tsx` — current memory/setup/PR/dev orchestration and pane lifecycle.
- `web/src/api.ts` — current API projections and workspace-memory calls.
- `web/src/components/WorkspaceOverview.tsx` — semantic surface to remove.
- `web/src/components/Tree.tsx`, `Dashboard.tsx`, `LaunchForm.tsx` — tree and launch controls.
- `web/src/components/TerminalPane.tsx`, `DiffPane.tsx`, `MarkdownPane.tsx`, `PaneGrid.tsx` —
  surfaces to preserve.
- `web/src/App.test.tsx`, `Tree.test.tsx`, `api.test.ts`, `usePanes.test.ts` — frontend seams.

## Verification

Run the frontend tests plus `make check`. Perform a real browser walkthrough with one worktree that
has no `.workspace`, two live sessions, a dirty diff, one optional Markdown file, and one dev app.
Repeat the terminal portion from a phone-sized viewport and confirm no automatic process launch or
page reload occurs.
