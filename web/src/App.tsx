import { useCallback, useEffect, useRef, useState, useSyncExternalStore } from 'react';
import {
  addProject,
  closeSession,
  createWorktree,
  fetchTree,
  launchSession,
  startDevApp,
  stopDevApp,
  trashWorktree,
  type AddProjectInput,
  type ConflictDetail,
  type DevConflict,
  type Tree as TreeData,
} from './api.ts';
import { sessionIdFromPath } from './deeplink.ts';
import { sessionTitle } from './sessionTitle.ts';
import { AddProjectForm } from './components/AddProjectForm.tsx';
import { Dashboard } from './components/Dashboard.tsx';
import { PaneGrid } from './components/PaneGrid.tsx';
import { Tree } from './components/Tree.tsx';
import { WorktreeOverview } from './components/WorktreeOverview.tsx';
import { isDepotUpdateReady, subscribeDepotUpdates } from './pwa.ts';
import { useEvents } from './useEvents.ts';
import { restorePanes, usePanes, type Pane } from './usePanes.ts';

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [addingProject, setAddingProject] = useState(false);
  const [selected, setSelected] = useState<{ project: string; worktree: string } | null>(null);
  const updateReady = useSyncExternalStore(
    subscribeDepotUpdates,
    isDepotUpdateReady,
    isDepotUpdateReady,
  );
  const layoutHydrated = useRef(false);
  const { panes, toggle, open, openEvicting, close, replace } = usePanes();
  const [mobileView, setMobileView] = useState<'tree' | 'navigator' | 'worktree' | 'panes'>('tree');
  const [mainSurface, setMainSurface] = useState<'dashboard' | 'worktree' | 'panes'>('dashboard');

  const refresh = useCallback(() => {
    fetchTree()
      .then((data) => {
        setTree(data);
        setError(null);
      })
      .catch((cause: unknown) => setError(String(cause)));
  }, []);

  useEffect(refresh, [refresh]);
  const events = useEvents(refresh);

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

  const openTerminal = useCallback(
    (session: string, title: string) => {
      open({ kind: 'terminal', id: session, title, session });
      setMainSurface('panes');
      setMobileView('panes');
    },
    [open],
  );

  const openDiff = useCallback(
    (project: string, worktree: string) =>
      togglePane({
        kind: 'diff',
        id: `diff:${project}/${worktree}`,
        title: `diff · ${worktree}`,
        project,
        worktree,
      }),
    [togglePane],
  );

  const openMarkdown = useCallback(
    (project: string, worktree: string) =>
      togglePane({
        kind: 'markdown',
        id: `file:${project}/${worktree}`,
        title: `file · ${worktree}`,
        project,
        worktree,
      }),
    [togglePane],
  );

  useEffect(() => {
    if (!tree || layoutHydrated.current) return;
    const sessions = tree.projects
      .flatMap((project) => project.worktrees)
      .flatMap((worktree) => worktree.sessions);
    const liveSessions = new Set(
      sessions
        .concat(tree.unassigned_sessions)
        .filter((session) => session.live)
        .map((session) => session.tmux_session),
    );
    const liveWorktrees = new Set(
      tree.projects.flatMap((project) =>
        project.worktrees
          .filter((worktree) => !worktree.missing)
          .map((worktree) => `${project.name}/${worktree.name}`),
      ),
    );
    const restored = restorePanes(
      window.localStorage.getItem('depot.panes.v1'),
      liveSessions,
      liveWorktrees,
    );
    if (restored.length > 0) replace(restored);
    layoutHydrated.current = true;
  }, [replace, tree]);

  useEffect(() => {
    if (layoutHydrated.current) {
      window.localStorage.setItem('depot.panes.v1', JSON.stringify(panes));
    }
  }, [panes]);

  const openSessions = new Set(
    panes.flatMap((pane) => (pane.kind === 'terminal' ? [pane.session] : [])),
  );

  const handleLaunch = useCallback(
    (project: string, worktree: string, launcher: string) => {
      launchSession(project, worktree, launcher)
        .then((session) => {
          openTerminal(session.tmux_session, sessionTitle(session));
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [openTerminal, refresh],
  );

  // Deep link: read /session/<id> once on load, then clean the URL so a refresh doesn't re-fire.
  const pendingSessionId = useRef<string | null>(null);
  useEffect(() => {
    const id = sessionIdFromPath(window.location.pathname);
    if (id) {
      pendingSessionId.current = id;
      window.history.replaceState({}, '', '/');
    }
  }, []);

  // Open the deep-linked session once the tree is known (id → tmux session). Unknown ids (a
  // closed session) resolve to nothing and are dropped. Evicting open: the restored layout can
  // already fill the pane cap, and a followed link must not be silently dropped.
  useEffect(() => {
    const id = pendingSessionId.current;
    if (!id || !tree) return;
    pendingSessionId.current = null; // one shot: an unknown/closed id is dropped, not re-scanned
    const session = tree.projects
      .flatMap((project) => project.worktrees)
      .flatMap((worktree) => worktree.sessions)
      .concat(tree.unassigned_sessions)
      .find((candidate) => candidate.id === id);
    if (!session) return;
    openEvicting({
      kind: 'terminal',
      id: session.tmux_session,
      title: sessionTitle(session),
      session: session.tmux_session,
    });
    setMainSurface('panes');
    setMobileView('panes');
  }, [tree, openEvicting]);

  const handleCloseSession = useCallback(
    (sessionId: string) => {
      if (!window.confirm('Close this session? Its tmux process will be killed.')) return;
      const allSessions = tree
        ? tree.projects
            .flatMap((project) => project.worktrees)
            .flatMap((worktree) => worktree.sessions)
            .concat(tree.unassigned_sessions)
        : [];
      const tmuxSession = allSessions.find((session) => session.id === sessionId)?.tmux_session;
      closeSession(sessionId)
        .then(() => {
          if (tmuxSession) close(tmuxSession);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [close, refresh, tree],
  );

  const handleSelectWorktree = useCallback((project: string, worktree: string) => {
    setSelected({ project, worktree });
    setMainSurface('worktree');
    setMobileView('worktree');
  }, []);

  const handleCreateWorktree = useCallback(
    (project: string, branch: string) => {
      createWorktree(project, branch)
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

  const selectedNode = selected
    ? (tree?.projects
        .find((project) => project.name === selected.project)
        ?.worktrees.find((worktree) => worktree.name === selected.worktree) ?? null)
    : null;

  const openDev = useCallback(
    (project: string, worktree: string) =>
      startDevApp(project, worktree).then((dev) => {
        openTerminal(dev.session, `dev · ${worktree}`);
        refresh();
      }),
    [openTerminal, refresh],
  );

  const handleStartDev = useCallback(
    (project: string, worktree: string) => {
      openDev(project, worktree).catch((cause: unknown) => {
        const detail = (cause as { detail?: DevConflict }).detail;
        if (detail?.reason === 'already_running') {
          refresh();
        } else if (detail?.reason === 'single_instance' && detail.running_worktree) {
          const running = detail.running_worktree;
          if (window.confirm(`Stop ${running} and start ${worktree}?`)) {
            stopDevApp(project, running)
              .then(() => openDev(project, worktree))
              .catch((next: unknown) => setError(String(next)));
          }
        } else {
          setError(String(cause));
        }
      });
    },
    [openDev, refresh],
  );

  const handleStopDev = useCallback(
    (project: string, worktree: string) =>
      stopDevApp(project, worktree)
        .then(refresh)
        .catch((cause: unknown) => setError(String(cause))),
    [refresh],
  );

  const handleTrash = useCallback(
    (project: string, worktree: string) => {
      if (!window.confirm(`Trash worktree "${worktree}"? This removes the Git checkout.`)) return;
      const sessions =
        tree?.projects
          .find((candidate) => candidate.name === project)
          ?.worktrees.find((candidate) => candidate.name === worktree)
          ?.sessions.map((session) => session.tmux_session) ?? [];
      const onTrashed = () => {
        sessions.forEach(close);
        setSelected(null);
        setMainSurface('dashboard');
        setMobileView('tree');
        refresh();
      };
      const conflictMessage = (cause: unknown) => {
        const detail = (cause as { detail?: ConflictDetail }).detail;
        return detail?.code === 'dev_app_running'
          ? `Cannot trash "${worktree}": its dev app is still running — stop it first.`
          : String(cause);
      };
      trashWorktree(project, worktree)
        .then(onTrashed)
        .catch((cause: unknown) => {
          const detail = (cause as { detail?: ConflictDetail }).detail;
          if (detail?.code === 'dirty_worktree') {
            if (
              window.confirm(
                `"${worktree}" has uncommitted changes. Trash it anyway and discard them?`,
              )
            ) {
              // The same conflict mapping applies on retry: a dev app can start while the
              // confirm dialog sits open.
              trashWorktree(project, worktree, true)
                .then(onTrashed)
                .catch((next: unknown) => setError(conflictMessage(next)));
            }
          } else {
            setError(conflictMessage(cause));
          }
        });
    },
    [close, refresh, tree],
  );

  const activeSurface =
    mainSurface === 'panes' && panes.length === 0
      ? selected
        ? 'worktree'
        : 'dashboard'
      : mainSurface === 'worktree' && !selected
        ? 'dashboard'
        : mainSurface;

  return (
    <div className="shell" data-mobile-view={mobileView}>
      <div className="mobile-bar">
        <span className="brand">depot</span>
        {mobileView === 'panes' ? (
          <button
            className="mobile-nav"
            onClick={() => {
              setMainSurface(selected ? 'worktree' : 'dashboard');
              setMobileView(selected ? 'worktree' : 'tree');
            }}
          >
            ‹ {selected ? 'worktree' : 'tree'}
          </button>
        ) : mobileView === 'worktree' ? (
          <div className="mobile-actions">
            <button
              className="mobile-nav"
              onClick={() => {
                setSelected(null);
                setMainSurface('dashboard');
                setMobileView('tree');
              }}
            >
              ‹ dashboard
            </button>
            <button className="mobile-nav" onClick={() => setMobileView('navigator')}>
              sessions
            </button>
          </div>
        ) : mobileView === 'navigator' ? (
          <button className="mobile-nav" onClick={() => setMobileView('tree')}>
            ‹ dashboard
          </button>
        ) : panes.length > 0 ? (
          <div className="mobile-actions">
            <button className="mobile-nav" onClick={() => setMobileView('navigator')}>
              tree
            </button>
            <button className="mobile-nav" onClick={() => setMobileView('panes')}>
              panes ({panes.length}) ›
            </button>
          </div>
        ) : (
          <button className="mobile-nav" onClick={() => setMobileView('navigator')}>
            tree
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
          <button
            className="refresh-tree"
            title="Refresh tree"
            aria-label="Refresh tree"
            onClick={refresh}
          >
            ↻
          </button>
          <button className="add-project" onClick={() => setAddingProject(true)}>
            Add project
          </button>
        </div>
        {events.status === 'offline' ? (
          <div className="events-offline" role="status">
            <span>Live updates disconnected — the tree may be stale.</span>
            <button
              onClick={() => {
                events.reconnect();
                refresh();
              }}
            >
              Reconnect
            </button>
          </div>
        ) : null}
        {error ? <p className="error">{error}</p> : null}
        {addingProject ? (
          <AddProjectForm onSubmit={handleAddProject} onCancel={() => setAddingProject(false)} />
        ) : null}
        {tree ? (
          <Tree
            tree={tree}
            openSessions={openSessions}
            onToggle={toggleTerminal}
            onLaunch={handleLaunch}
            onCloseSession={handleCloseSession}
            onSelectWorktree={handleSelectWorktree}
            onCreateWorktree={handleCreateWorktree}
            onTrash={handleTrash}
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
          {selected ? (
            <button
              className={activeSurface === 'worktree' ? 'active' : ''}
              aria-label={`Show worktree ${selected.worktree}`}
              aria-pressed={activeSurface === 'worktree'}
              onClick={() => {
                setMainSurface('worktree');
                setMobileView('worktree');
              }}
            >
              {selected.worktree}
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
        ) : activeSurface === 'worktree' && selected && selectedNode ? (
          <WorktreeOverview
            project={selected.project}
            worktree={selectedNode}
            tree={tree ?? { projects: [], unassigned_sessions: [], launchers: [] }}
            openSessions={openSessions}
            onOpenSession={openTerminal}
            onLaunch={(launcher) => handleLaunch(selected.project, selected.worktree, launcher)}
            onStartDev={() => handleStartDev(selected.project, selected.worktree)}
            onStopDev={() => handleStopDev(selected.project, selected.worktree)}
            onTrash={() => handleTrash(selected.project, selected.worktree)}
            onOpenDiff={() => openDiff(selected.project, selected.worktree)}
            onOpenMarkdown={() => openMarkdown(selected.project, selected.worktree)}
          />
        ) : tree ? (
          <Dashboard
            tree={tree}
            onSelectWorktree={handleSelectWorktree}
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
