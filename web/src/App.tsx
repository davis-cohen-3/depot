import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import {
  addProject,
  archiveWorkspace,
  closeChat,
  createPr,
  createWorkspace,
  createWorkspaceCheckpoint,
  fetchPrStatus,
  fetchTree,
  fetchWorkspaceMemory,
  fetchWorkspaceSetup,
  initializeWorkspaceMemory,
  launchChat,
  retryWorkspaceSetup,
  startDevServer,
  stopDevServer,
  trashWorkspace,
  unarchiveWorkspace,
  type DevConflict,
  type AddProjectInput,
  type Tree as TreeData,
  type WorkspaceMemoryProjection,
  type WorkspaceCheckpointInput,
  type WorkspaceSetupProjection,
} from './api.ts';
import { AddProjectForm } from './components/AddProjectForm.tsx';
import { Dashboard } from './components/Dashboard.tsx';
import { WorkspaceOverview } from './components/WorkspaceOverview.tsx';
import { Tree } from './components/Tree.tsx';
import { PaneGrid } from './components/PaneGrid.tsx';
import { useEvents, type DaemonEvent } from './useEvents.ts';
import { restorePanes, usePanes, type Pane } from './usePanes.ts';
import { chatIdFromPath } from './deeplink.ts';
import { isDepotUpdateReady, subscribeDepotUpdates } from './pwa.ts';

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [prBadges, setPrBadges] = useState<Record<string, string>>({});
  const [setupLogs, setSetupLogs] = useState<Record<string, string[]>>({});
  const [addingProject, setAddingProject] = useState(false);
  const [selectedWorkspace, setSelectedWorkspace] = useState<{
    project: string;
    workspace: string;
    memoryInitialized: boolean;
  } | null>(null);
  const [workspaceMemory, setWorkspaceMemory] = useState<WorkspaceMemoryProjection | null>(null);
  const [workspaceSetup, setWorkspaceSetup] = useState<WorkspaceSetupProjection | null>(null);
  const [workspaceLoading, setWorkspaceLoading] = useState(false);
  const updateReady = useSyncExternalStore(
    subscribeDepotUpdates,
    isDepotUpdateReady,
    isDepotUpdateReady,
  );
  const layoutHydrated = useRef(false);
  const prFetched = useRef<Set<string>>(new Set());
  const { panes, toggle, open, close, replace } = usePanes();
  // Phone layout is tree-OR-single-pane (no grid); this drives which the shell shows. Ignored on
  // desktop, where CSS keeps both. Opening a pane navigates to it; a bar button returns to the tree.
  const [mobileView, setMobileView] = useState<'tree' | 'navigator' | 'workspace' | 'panes'>(
    'tree',
  );
  const [mainSurface, setMainSurface] = useState<'dashboard' | 'workspace' | 'panes'>('dashboard');

  // Navigate to the pane view only when a toggle OPENS a pane — closing one from the tree must
  // leave the user on the tree, not on an empty panes screen.
  const togglePane = useCallback(
    (pane: Pane) => {
      const willClose = panes.some((existing) => existing.id === pane.id);
      toggle(pane);
      if (!willClose) {
        setMainSurface('panes');
        setMobileView('panes');
      }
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
      setMainSurface('panes');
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

  useEffect(() => {
    if (!tree || layoutHydrated.current) return;
    const chats = tree.projects
      .flatMap((project) => project.workspaces)
      .flatMap((workspace) => workspace.chats)
      .concat(tree.unassigned);
    const liveSessions = new Set(
      chats.filter((chat) => chat.live).map((chat) => chat.tmux_session),
    );
    const liveWorkspaces = new Set(
      tree.projects.flatMap((project) =>
        project.workspaces
          .filter((workspace) => !workspace.missing)
          .map((workspace) => `${project.name}/${workspace.name}`),
      ),
    );
    const restored = restorePanes(
      window.localStorage.getItem('depot.panes.v1'),
      liveSessions,
      liveWorkspaces,
    );
    // Only reinstate a saved layout; a bare replace([]) would wipe a pane the user opened while
    // this effect was still pending (its flush can land after the click), the intermittent flake.
    if (restored.length > 0) replace(restored);
    layoutHydrated.current = true;
  }, [replace, tree]);

  useEffect(() => {
    if (!layoutHydrated.current) return;
    window.localStorage.setItem('depot.panes.v1', JSON.stringify(panes));
  }, [panes]);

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

  const handleAddProject = useCallback(
    (input: AddProjectInput) => {
      addProject(input)
        .then(() => {
          setAddingProject(false);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh],
  );

  const handleSelectWorkspace = useCallback(
    (project: string, workspace: string, memoryInitialized: boolean) => {
      setSelectedWorkspace({ project, workspace, memoryInitialized });
      setMainSurface('workspace');
      setMobileView('workspace');
      setWorkspaceMemory(null);
      setWorkspaceSetup(null);
      setWorkspaceLoading(true);
      const memoryRequest = memoryInitialized
        ? fetchWorkspaceMemory(project, workspace)
        : Promise.resolve(null);
      Promise.all([memoryRequest, fetchWorkspaceSetup(project, workspace)])
        .then(([memory, setup]) => {
          setWorkspaceMemory(memory);
          setWorkspaceSetup(setup);
          setError(null);
        })
        .catch((cause: unknown) => setError(String(cause)))
        .finally(() => setWorkspaceLoading(false));
    },
    [],
  );

  const handleInitializeMemory = useCallback(
    (title: string, objective: string) => {
      if (!selectedWorkspace) return;
      const { project, workspace } = selectedWorkspace;
      initializeWorkspaceMemory(project, workspace, title, objective)
        .then(() =>
          Promise.all([
            fetchWorkspaceMemory(project, workspace),
            fetchWorkspaceSetup(project, workspace),
          ]),
        )
        .then(([memory, setup]) => {
          setWorkspaceMemory(memory);
          setWorkspaceSetup(setup);
          setSelectedWorkspace({ project, workspace, memoryInitialized: true });
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh, selectedWorkspace],
  );

  const handleCheckpoint = useCallback(
    (input: WorkspaceCheckpointInput) => {
      if (!selectedWorkspace) return;
      const { project, workspace } = selectedWorkspace;
      createWorkspaceCheckpoint(project, workspace, input)
        .then(() => fetchWorkspaceMemory(project, workspace))
        .then(setWorkspaceMemory)
        .catch((cause: unknown) => setError(String(cause)));
    },
    [selectedWorkspace],
  );

  const handleRetrySetup = useCallback(() => {
    if (!selectedWorkspace) return;
    const { project, workspace } = selectedWorkspace;
    retryWorkspaceSetup(project, workspace)
      .then(() => fetchWorkspaceSetup(project, workspace))
      .then(setWorkspaceSetup)
      .catch((cause: unknown) => setError(String(cause)));
  }, [selectedWorkspace]);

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

  const selectedWorkspaceNode = selectedWorkspace
    ? (tree?.projects
        .find((project) => project.name === selectedWorkspace.project)
        ?.workspaces.find((workspace) => workspace.name === selectedWorkspace.workspace) ?? null)
    : null;
  const activeSurface =
    mainSurface === 'panes' && panes.length === 0
      ? selectedWorkspace
        ? 'workspace'
        : 'dashboard'
      : mainSurface === 'workspace' && !selectedWorkspace
        ? 'dashboard'
        : mainSurface;
  return (
    <div className="shell" data-mobile-view={mobileView}>
      <div className="mobile-bar">
        <span className="brand">depot</span>
        {mobileView === 'panes' ? (
          <button
            className="mobile-nav"
            title={selectedWorkspace ? 'back to workspace' : 'back to tree'}
            onClick={() => {
              setMainSurface(selectedWorkspace ? 'workspace' : 'dashboard');
              setMobileView(selectedWorkspace ? 'workspace' : 'tree');
            }}
          >
            ‹ {selectedWorkspace ? 'workspace' : 'tree'}
          </button>
        ) : mobileView === 'workspace' ? (
          <div className="mobile-actions">
            <button
              className="mobile-nav"
              title="back to dashboard"
              onClick={() => {
                setSelectedWorkspace(null);
                setMainSurface('dashboard');
                setMobileView('tree');
              }}
            >
              ‹ dashboard
            </button>
            <button className="mobile-nav" onClick={() => setMobileView('navigator')}>
              chats
            </button>
          </div>
        ) : mobileView === 'navigator' ? (
          <button
            className="mobile-nav"
            onClick={() => {
              setMainSurface('dashboard');
              setMobileView('tree');
            }}
          >
            ‹ dashboard
          </button>
        ) : panes.length > 0 ? (
          <div className="mobile-actions">
            <button className="mobile-nav" onClick={() => setMobileView('navigator')}>
              chats
            </button>
            <button
              className="mobile-nav"
              title="show panes"
              onClick={() => {
                setMainSurface('panes');
                setMobileView('panes');
              }}
            >
              panes ({panes.length}) ›
            </button>
          </div>
        ) : (
          <button className="mobile-nav" onClick={() => setMobileView('navigator')}>
            chats
          </button>
        )}
      </div>
      {updateReady ? (
        <div className="update-banner" role="status">
          <span>A newer Depot build is ready.</span>
          <button onClick={() => window.location.reload()}>Reload Depot</button>
        </div>
      ) : null}
      <aside className="sidebar">
        <div className="sidebar-heading">
          <h1 className="brand">depot</h1>
          <button className="add-project" onClick={() => setAddingProject(true)}>
            Add project
          </button>
        </div>
        {error ? <p className="error">{error}</p> : null}
        {addingProject ? (
          <AddProjectForm onSubmit={handleAddProject} onCancel={() => setAddingProject(false)} />
        ) : null}
        {tree ? (
          <Tree
            tree={tree}
            openSessions={openSessions}
            prBadges={prBadges}
            setupLogs={setupLogs}
            onToggle={toggleTerminal}
            onLaunch={handleLaunch}
            onCloseChat={handleCloseChat}
            onSelectWorkspace={handleSelectWorkspace}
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
      <div className="content-stage">
        <nav className="cockpit-nav" aria-label="View switcher">
          <button
            className={activeSurface === 'dashboard' ? 'active' : ''}
            aria-label="Show dashboard"
            aria-pressed={activeSurface === 'dashboard'}
            onClick={() => {
              setMainSurface('dashboard');
              setMobileView('tree');
            }}
          >
            Dashboard
          </button>
          {selectedWorkspace ? (
            <button
              className={activeSurface === 'workspace' ? 'active' : ''}
              aria-label={`Show workspace ${selectedWorkspace.workspace}`}
              aria-pressed={activeSurface === 'workspace'}
              onClick={() => {
                setMainSurface('workspace');
                setMobileView('workspace');
              }}
            >
              {selectedWorkspace.workspace}
            </button>
          ) : null}
          {panes.length > 0 ? (
            <button
              className={activeSurface === 'panes' ? 'active' : ''}
              aria-label={`Show ${panes.length} open ${panes.length === 1 ? 'pane' : 'panes'}`}
              aria-pressed={activeSurface === 'panes'}
              onClick={() => {
                setMainSurface('panes');
                setMobileView('panes');
              }}
            >
              Panes <span>{panes.length}</span>
            </button>
          ) : null}
        </nav>
        {activeSurface === 'panes' ? (
          <PaneGrid panes={panes} onClose={close} />
        ) : activeSurface === 'workspace' && selectedWorkspace ? (
          <WorkspaceOverview
            project={selectedWorkspace.project}
            workspace={selectedWorkspace.workspace}
            memory={workspaceMemory}
            setup={workspaceSetup}
            memoryInitialized={selectedWorkspace.memoryInitialized}
            loading={workspaceLoading}
            chats={selectedWorkspaceNode?.chats ?? []}
            profiles={tree?.profiles ?? []}
            profileStatuses={tree?.profile_statuses}
            openSessions={openSessions}
            onOpenChat={toggleTerminal}
            onLaunch={(profile, prompt) =>
              handleLaunch(selectedWorkspace.project, selectedWorkspace.workspace, profile, prompt)
            }
            onCheckpoint={handleCheckpoint}
            onRetrySetup={handleRetrySetup}
            onInitialize={handleInitializeMemory}
          />
        ) : tree ? (
          <Dashboard
            tree={tree}
            onSelectWorkspace={handleSelectWorkspace}
            onAddProject={() => {
              setAddingProject(true);
              setMobileView('navigator');
            }}
          />
        ) : (
          <main className="dashboard loading">Loading Depot…</main>
        )}
      </div>
    </div>
  );
}
