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
import { usePanes, type Pane } from './usePanes.ts';
import { chatIdFromPath } from './deeplink.ts';

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [prBadges, setPrBadges] = useState<Record<string, string>>({});
  const [setupLogs, setSetupLogs] = useState<Record<string, string[]>>({});
  const prFetched = useRef<Set<string>>(new Set());
  const { panes, toggle, open, close } = usePanes();
  // Phone layout is tree-OR-single-pane (no grid); this drives which the shell shows. Ignored on
  // desktop, where CSS keeps both. Opening a pane navigates to it; a bar button returns to the tree.
  const [mobileView, setMobileView] = useState<'tree' | 'panes'>('tree');

  // Navigate to the pane view only when a toggle OPENS a pane — closing one from the tree must
  // leave the user on the tree, not on an empty panes screen.
  const togglePane = useCallback(
    (pane: Pane) => {
      const willClose = panes.some((existing) => existing.id === pane.id);
      toggle(pane);
      if (!willClose) setMobileView('panes');
    },
    [panes, toggle],
  );

  const toggleTerminal = useCallback(
    (session: string, title: string) =>
      togglePane({ kind: 'terminal', id: session, title, session }),
    [togglePane],
  );

  // Always-open (never toggles closed) + navigate — for launch/dev (new sessions) and deep links.
  const openTerminal = useCallback(
    (session: string, title: string) => {
      open({ kind: 'terminal', id: session, title, session });
      setMobileView('panes');
    },
    [open],
  );

  const openDiff = useCallback(
    (project: string, workspace: string) =>
      togglePane({
        kind: 'diff',
        id: `diff:${project}/${workspace}`,
        title: `diff · ${workspace}`,
        project,
        workspace,
      }),
    [togglePane],
  );

  const openMarkdown = useCallback(
    (project: string, workspace: string) =>
      togglePane({
        kind: 'markdown',
        id: `md:${project}/${workspace}`,
        title: `md · ${workspace}`,
        project,
        workspace,
      }),
    [togglePane],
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

  // ntfy deep link: read /chat/<id> once on load, then clean the URL so a refresh doesn't re-fire.
  const pendingChatId = useRef<string | null>(null);
  useEffect(() => {
    const id = chatIdFromPath(window.location.pathname);
    if (id) {
      pendingChatId.current = id;
      window.history.replaceState({}, '', '/');
    }
  }, []);

  // Open the deep-linked chat once the tree is known (id → tmux session). Unknown ids (a closed
  // chat) resolve to nothing and are dropped.
  useEffect(() => {
    const id = pendingChatId.current;
    if (!id || !tree) return;
    pendingChatId.current = null; // one shot: an unknown/closed id is dropped, not re-scanned
    const chat = tree.projects
      .flatMap((project) => project.workspaces)
      .flatMap((workspace) => workspace.chats)
      .concat(tree.unassigned)
      .find((candidate) => candidate.id === id);
    if (chat) openTerminal(chat.tmux_session, `${chat.profile} · ${chat.tmux_session}`);
  }, [tree, openTerminal]);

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
          openTerminal(chat.tmux_session, `${chat.profile} · ${chat.tmux_session}`);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh, openTerminal],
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
    (project: string, branch: string, title: string, objective: string) => {
      createWorkspace(project, branch, title, objective)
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
        openTerminal(dev.session, `dev · ${workspace}`);
        refresh();
      }),
    [refresh, openTerminal],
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
    <div className="shell" data-mobile-view={mobileView}>
      <div className="mobile-bar">
        <span className="brand">depot</span>
        {mobileView === 'panes' ? (
          <button className="mobile-nav" title="back to tree" onClick={() => setMobileView('tree')}>
            ‹ tree
          </button>
        ) : panes.length > 0 ? (
          <button className="mobile-nav" title="show panes" onClick={() => setMobileView('panes')}>
            panes ({panes.length}) ›
          </button>
        ) : null}
      </div>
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
