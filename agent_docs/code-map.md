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
| `web/src/App.tsx` | Tree refresh, worktree selection, explicit operational actions, pane state. |
| `web/src/api.ts` | Canonical tree/session/worktree/dev/file/diff requests. |
| `web/src/components/Tree.tsx` | Projects → Git worktrees → sessions and actions. |
| `web/src/components/WorktreeOverview.tsx` | Selected worktree control room. |
| `web/src/components/TerminalPane.tsx` | Touch-usable terminal attachment. |
| `web/src/components/DiffPane.tsx` / `MarkdownPane.tsx` | Read-only file surfaces. |
| `web/src/usePanes.ts` / `useEvents.ts` / `pwa.ts` | Bounded pane persistence, lossy refresh, cached shell updates. |
