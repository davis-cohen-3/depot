import { useCallback, useEffect, useRef, useState } from 'react';
import {
  archiveWorkspace,
  closeChat,
  createPr,
  createWorkspace,
  fetchPrStatus,
  fetchTree,
  launchChat,
  startDevServer,
  stopDevServer,
  trashWorkspace,
  unarchiveWorkspace,
  type DevConflict,
  type Tree as TreeData,
} from './api.ts';
import { Tree } from './components/Tree.tsx';
import { PaneGrid } from './components/PaneGrid.tsx';
import { useEvents, type DaemonEvent } from './useEvents.ts';
import { usePanes } from './usePanes.ts';

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [prBadges, setPrBadges] = useState<Record<string, string>>({});
  const [setupLogs, setSetupLogs] = useState<Record<string, string[]>>({});
  const prFetched = useRef<Set<string>>(new Set());
  const { panes, toggle, close } = usePanes();

  const toggleTerminal = useCallback(
    (session: string, title: string) => toggle({ kind: 'terminal', id: session, title, session }),
    [toggle],
  );

  const openDiff = useCallback(
    (project: string, workspace: string) =>
      toggle({
        kind: 'diff',
        id: `diff:${project}/${workspace}`,
        title: `diff · ${workspace}`,
        project,
        workspace,
      }),
    [toggle],
  );

  const openMarkdown = useCallback(
    (project: string, workspace: string) =>
      toggle({
        kind: 'markdown',
        id: `md:${project}/${workspace}`,
        title: `md · ${workspace}`,
        project,
        workspace,
      }),
    [toggle],
  );

  const refresh = useCallback(() => {
    fetchTree()
      .then((data) => {
        setTree(data);
        setError(null);
      })
      .catch((cause: unknown) => setError(String(cause)));
  }, []);

  const handleEvent = useCallback((event: DaemonEvent) => {
    if (!event.project || !event.workspace) return;
    const key = `${event.project}/${event.workspace}`;
    if (event.type === 'setup_output') {
      setSetupLogs((current) => ({
        ...current,
        [key]: [...(current[key] ?? []), event.line ?? ''],
      }));
    } else if (event.type === 'setup_done' || event.type === 'setup_failed') {
      const marker =
        event.type === 'setup_done' ? '✓ setup complete' : `✗ setup failed (${event.code})`;
      setSetupLogs((current) => ({ ...current, [key]: [...(current[key] ?? []), marker] }));
    }
  }, []);

  useEffect(refresh, [refresh]);
  useEvents(refresh, handleEvent);

  // Lazy, once-per-workspace PR status so a pre-existing PR shows its badge on load.
  useEffect(() => {
    if (!tree) return;
    for (const project of tree.projects) {
      for (const workspace of project.workspaces) {
        if (workspace.missing || workspace.archived) continue;
        const key = `${project.name}/${workspace.name}`;
        if (prFetched.current.has(key)) continue;
        prFetched.current.add(key);
        fetchPrStatus(project.name, workspace.name)
          .then((status) => {
            if (status && status !== '—') setPrBadges((current) => ({ ...current, [key]: status }));
          })
          .catch(() => {});
      }
    }
  }, [tree]);

  const openSessions = new Set(
    panes.flatMap((pane) => (pane.kind === 'terminal' ? [pane.session] : [])),
  );

  const handleLaunch = useCallback(
    (project: string, workspace: string, profile: string, prompt: string) => {
      launchChat(project, workspace, profile, prompt)
        .then((chat) => {
          toggleTerminal(chat.tmux_session, `${chat.profile} · ${chat.tmux_session}`);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh, toggleTerminal],
  );

  const handleCloseChat = useCallback(
    (chatId: string) => {
      if (!window.confirm('Close this chat? Its tmux session will be killed.')) return;
      const session = tree?.projects
        .flatMap((project) => project.workspaces)
        .flatMap((workspace) => workspace.chats)
        .concat(tree.unassigned)
        .find((chat) => chat.id === chatId)?.tmux_session;
      closeChat(chatId)
        .then(() => {
          if (session) close(session);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [close, refresh, tree],
  );

  const handleCreateWorkspace = useCallback(
    (project: string, branch: string) => {
      createWorkspace(project, branch)
        .then(refresh)
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh],
  );

  const handleArchive = useCallback(
    (project: string, workspace: string) => {
      archiveWorkspace(project, workspace)
        .then(refresh)
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh],
  );

  const handleUnarchive = useCallback(
    (project: string, workspace: string) => {
      unarchiveWorkspace(project, workspace)
        .then(refresh)
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh],
  );

  const handleTrash = useCallback(
    (project: string, workspace: string) => {
      if (!window.confirm(`Trash workspace "${workspace}"? This deletes the worktree.`)) return;
      const sessions =
        tree?.projects
          .find((candidate) => candidate.name === project)
          ?.workspaces.find((candidate) => candidate.name === workspace)
          ?.chats.map((chat) => chat.tmux_session) ?? [];
      trashWorkspace(project, workspace)
        .then(() => {
          sessions.forEach(close);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [close, refresh, tree],
  );

  const handleCreatePr = useCallback(
    (project: string, workspace: string, title: string, body: string) => {
      createPr(project, workspace, title, body)
        .then(() => fetchPrStatus(project, workspace))
        .then((status) =>
          setPrBadges((current) => ({ ...current, [`${project}/${workspace}`]: status })),
        )
        .catch((cause: unknown) => setError(String(cause)));
    },
    [],
  );

  const devSession = useCallback(
    (project: string, workspace: string) =>
      tree?.projects
        .find((candidate) => candidate.name === project)
        ?.workspaces.find((candidate) => candidate.name === workspace)?.dev_server?.session,
    [tree],
  );

  const openDevServer = useCallback(
    (project: string, workspace: string) =>
      startDevServer(project, workspace).then((dev) => {
        toggleTerminal(dev.session, `dev · ${workspace}`);
        refresh();
      }),
    [refresh, toggleTerminal],
  );

  const handleStartDev = useCallback(
    (project: string, workspace: string) => {
      openDevServer(project, workspace).catch((cause: unknown) => {
        const detail = (cause as { detail?: DevConflict }).detail;
        // Already up (stale tree / double-click) — nothing to do but resync so its pill shows.
        if (detail?.reason === 'already_running') {
          refresh();
          return;
        }
        // single_instance: another workspace holds the one slot — offer stop-and-start.
        if (detail?.reason === 'single_instance' && detail.running_workspace) {
          const running = detail.running_workspace;
          if (
            window.confirm(
              `${project} runs one dev server at a time — "${running}" is up. ` +
                `Stop it and start "${workspace}"?`,
            )
          ) {
            const runningSession = devSession(project, running);
            stopDevServer(project, running)
              .then(() => {
                if (runningSession) close(runningSession);
                return openDevServer(project, workspace);
              })
              .catch((next: unknown) => setError(String(next)));
          }
          return;
        }
        setError(String(cause));
      });
    },
    [openDevServer, refresh, devSession, close],
  );

  const handleStopDev = useCallback(
    (project: string, workspace: string) => {
      const session = devSession(project, workspace);
      stopDevServer(project, workspace)
        .then(() => {
          if (session) close(session);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [close, refresh, devSession],
  );

  return (
    <div className="shell">
      <aside className="sidebar">
        <h1 className="brand">depot</h1>
        {error ? <p className="error">{error}</p> : null}
        {tree ? (
          <Tree
            tree={tree}
            openSessions={openSessions}
            prBadges={prBadges}
            setupLogs={setupLogs}
            onToggle={toggleTerminal}
            onLaunch={handleLaunch}
            onCloseChat={handleCloseChat}
            onCreateWorkspace={handleCreateWorkspace}
            onArchive={handleArchive}
            onUnarchive={handleUnarchive}
            onTrash={handleTrash}
            onCreatePr={handleCreatePr}
            onStartDev={handleStartDev}
            onStopDev={handleStopDev}
            onOpenDiff={openDiff}
            onOpenMarkdown={openMarkdown}
          />
        ) : (
          <p className="loading">loading…</p>
        )}
      </aside>
      <PaneGrid panes={panes} onClose={close} />
    </div>
  );
}
