# Code map

## Python runtime

| Path | Responsibility |
|---|---|
| `src/depot/cli.py` | `doctor`, `install`, and `project add`; no workspace-memory commands. |
| `src/depot/config.py` | Frozen `Project` and opaque `LaunchPreset` loaders. |
| `src/depot/project_registry.py` | Atomic machine-local project registration. |
| `src/depot/worktrees.py` | Git discovery, branch validation, lifecycle hooks (setup_cmd on create, archive_cmd gating trash). |
| `src/depot/daemon/app.py` | Canonical HTTP/WS surface, locks, trash guards, static shell. |
| `src/depot/daemon/store.py` | Minimal operational `Session` registry and safe legacy DB opening. |
| `src/depot/daemon/tmux.py` | Tagged session/dev lifecycle and terminal viewer sessions. |
| `src/depot/daemon/launch.py` | Opaque launch preset → tagged tmux + Session row. |
| `src/depot/daemon/reconcile.py` | Restart reconciliation by new tags, with legacy tag migration. |
| `src/depot/daemon/tree.py` | Git/tmux/SQLite live tree projection. |
| `src/depot/daemon/dev_servers.py` | Tagged persistent dev apps and port environment. |
| `src/depot/daemon/artifacts.py` / `diff.py` / `confine.py` | Read-only confined files and Git diffs. |
| `src/depot/daemon/bridge.py` | PTY/WebSocket terminal bridge. |
| `src/depot/daemon/middleware.py` | Exact Host/Origin fail-closed guard. |

`providers.py`, classifier/monitor/notification modules, and the old `workspace/` package were
removed. PR status remains isolated legacy code with no V1 import path.

## Web runtime

| Path | Responsibility |
|---|---|
| `web/src/App.tsx` | Tree refresh, worktree selection, pane state, phone routing (list ↔ pane, sheet). |
| `web/src/api.ts` / `api-types.ts` | Canonical tree/session/worktree/dev/file/diff requests; generated contract. |
| `web/src/tree-model.ts` | Session labels and ordinals, pane titles, git summary, tree lookups. |
| `web/src/keybar.ts` | The phone key bar's byte vocabulary: `keySequence`, `withStickyCtrl`. |
| `web/src/components/Rail.tsx` | Desktop left rail: projects → worktrees → sessions. |
| `web/src/components/ContextBar.tsx` | Desktop: every action for the selected worktree, in one place. |
| `web/src/components/LaunchMenu.tsx` / `EmptyStage.tsx` | Launcher lists (menu or buttons); the stage with no pane open. |
| `web/src/components/NewWorktreeForm.tsx` / `AddProjectForm.tsx` | Worktree creation; project registration. |
| `web/src/components/PhoneList.tsx` | Phone home: projects → worktree cards → session rows. |
| `web/src/components/WorktreeSheet.tsx` | Phone: the bottom sheet of actions for one worktree (and the sheet shell). |
| `web/src/components/KeyBar.tsx` | Phone: esc / tab / sticky ctrl / arrows above the keyboard. |
| `web/src/components/PaneGrid.tsx` / `PaneMenu.tsx` / `PaneIcons.tsx` | Pane layout, the pane ⋯ menu, shared glyphs. |
| `web/src/components/TerminalPane.tsx` | Terminal attachment; owns the only write path to `/ws/term`. |
| `web/src/components/DiffPane.tsx` / `MarkdownPane.tsx` | Read-only file surfaces. |
| `web/src/usePanes.ts` / `useEvents.ts` / `pwa.ts` | Bounded pane persistence, lossy refresh, cached shell updates. |
| `web/src/useIsPhone.ts` / `deeplink.ts` / `markdown.ts` | The 720px breakpoint in JS, `/session/<id>` links, markdown rendering. |
| `web/src/styles.css` | The whole shell's stylesheet; phone rules live under `@media (max-width: 720px)`. |
