import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';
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
  type DevConflict,
  type SessionNode,
  type TrashConflict,
  type Tree as TreeData,
} from './api.ts';
import { sessionIdFromPath } from './deeplink.ts';
import {
  allSessions,
  findWorktree,
  paneTitle,
  sessionLabels,
  unassignedLabel,
} from './tree-model.ts';
import { AddProjectForm } from './components/AddProjectForm.tsx';
import { ContextBar, type ContextMenu } from './components/ContextBar.tsx';
import { EmptyStage } from './components/EmptyStage.tsx';
import { NewWorktreeForm } from './components/NewWorktreeForm.tsx';
import { PaneGrid } from './components/PaneGrid.tsx';
import { PhoneList } from './components/PhoneList.tsx';
import { Rail } from './components/Rail.tsx';
import { Sheet, WorktreeSheet } from './components/WorktreeSheet.tsx';
import { isDepotUpdateReady, subscribeDepotUpdates } from './pwa.ts';
import { useEvents } from './useEvents.ts';
import { useIsPhone } from './useIsPhone.ts';
import { restorePanes, usePanes, type Pane } from './usePanes.ts';

type Selection = { project: string; worktree: string };

const PANES_KEY = 'depot.panes.v1';
const SELECTED_KEY = 'depot.selected.v1';

function readSelection(): Selection | null {
  try {
    const parsed: unknown = JSON.parse(window.localStorage.getItem(SELECTED_KEY) ?? 'null');
    if (!parsed || typeof parsed !== 'object') return null;
    const { project, worktree } = parsed as Record<string, unknown>;
    return typeof project === 'string' && typeof worktree === 'string'
      ? { project, worktree }
      : null;
  } catch {
    return null;
  }
}

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  // Hydrated lazily from storage and only ever *painted* through findWorktree below, so a stale
  // depot.selected.v1 resolves to nothing rather than dressing the stage as another worktree.
  const [selected, setSelected] = useState<Selection | null>(readSelection);
  const [menu, setMenu] = useState<ContextMenu>(null);
  const [creatingWorktree, setCreatingWorktree] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [addingProject, setAddingProject] = useState(false);
  const [phoneView, setPhoneView] = useState<'list' | 'pane'>('list');
  const [sheet, setSheet] = useState<Selection | null>(null);
  const [activePaneId, setActivePaneId] = useState<string | null>(null);
  const { panes, open, close, replace } = usePanes();
  const phone = useIsPhone();
  const layoutHydrated = useRef(false);
  const updateReady = useSyncExternalStore(
    subscribeDepotUpdates,
    isDepotUpdateReady,
    isDepotUpdateReady,
  );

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

  const openPane = useCallback(
    (pane: Pane) => {
      open(pane);
      setActivePaneId(pane.id);
      setPhoneView('pane');
      setMenu(null);
      setSheet(null);
    },
    [open],
  );

  // Restore the persisted layout against the first live tree: a pane whose session has died must
  // never reconnect to a socket that is gone.
  useEffect(() => {
    if (!tree || layoutHydrated.current) return;
    layoutHydrated.current = true;
    const liveSessions = new Set(
      allSessions(tree)
        .filter((session) => session.live)
        .map((session) => session.tmux_session),
    );
    for (const project of tree.projects) {
      for (const worktree of project.worktrees) {
        if (worktree.dev_app?.state === 'live') liveSessions.add(worktree.dev_app.session);
      }
    }
    const liveWorktrees = new Set(
      tree.projects.flatMap((project) =>
        project.worktrees
          .filter((worktree) => !worktree.missing)
          .map((worktree) => `${project.name}/${worktree.name}`),
      ),
    );
    const restored = restorePanes(
      window.localStorage.getItem(PANES_KEY),
      liveSessions,
      liveWorktrees,
    );
    if (restored.length > 0) replace(restored);
  }, [replace, tree]);

  useEffect(() => {
    if (!layoutHydrated.current) return;
    window.localStorage.setItem(PANES_KEY, JSON.stringify(panes));
  }, [panes]);

  useEffect(() => {
    window.localStorage.setItem(SELECTED_KEY, JSON.stringify(selected));
  }, [selected]);

  const openSessions = useMemo(
    () => new Set(panes.flatMap((pane) => (pane.kind === 'terminal' ? [pane.session] : []))),
    [panes],
  );

  // tmux session → the worktree and label it belongs to, so pane titles and the pane menu follow
  // the tree rather than whatever was true when the pane was opened.
  const sessionIndex = useMemo(() => {
    const index = new Map<
      string,
      { title: string; endable: boolean; label: string; worktree: string; meta: string }
    >();
    if (!tree) return index;
    for (const project of tree.projects) {
      for (const worktree of project.worktrees) {
        const labels = sessionLabels(worktree.sessions);
        const meta = [project.name, worktree.branch].filter(Boolean).join(' · ');
        for (const session of worktree.sessions) {
          const label = labels.get(session.id) ?? session.launcher;
          index.set(session.tmux_session, {
            title: paneTitle('terminal', label, worktree.name),
            endable: true,
            label,
            worktree: worktree.name,
            meta,
          });
        }
        if (worktree.dev_app) {
          index.set(worktree.dev_app.session, {
            title: paneTitle('dev', '', worktree.name),
            endable: false,
            label: 'dev',
            worktree: worktree.name,
            meta,
          });
        }
      }
    }
    for (const session of tree.unassigned_sessions) {
      index.set(session.tmux_session, {
        title: unassignedLabel(session),
        endable: true,
        label: session.launcher || session.kind,
        worktree: session.tmux_session,
        meta: 'unassigned',
      });
    }
    return index;
  }, [tree]);

  const displayPanes = useMemo(
    () =>
      panes.map((pane) =>
        pane.kind === 'terminal'
          ? { ...pane, title: sessionIndex.get(pane.session)?.title ?? pane.title }
          : pane,
      ),
    [panes, sessionIndex],
  );

  const endable = useMemo(
    () =>
      new Set(
        [...sessionIndex.entries()]
          .filter(([, entry]) => entry.endable)
          .map(([tmuxSession]) => tmuxSession),
      ),
    [sessionIndex],
  );

  // A session that ends elsewhere — another device, or the desktop — simply stops appearing in the
  // daemon's tree. When that happens to the pane the phone is showing full-screen, fall back to the
  // list instead of leaving a dead terminal up. Judged against the *previous* tree rather than mere
  // absence: a session opened straight after launchSession is not in the tree yet, and must not be
  // mistaken for one that went away.
  const knownSessions = useRef<ReadonlySet<string> | null>(null);
  useEffect(() => {
    const previous = knownSessions.current;
    knownSessions.current = new Set(sessionIndex.keys());
    if (!previous) return;
    const active = panes.find((pane) => pane.id === activePaneId);
    if (active?.kind !== 'terminal') return;
    if (previous.has(active.session) && !sessionIndex.has(active.session)) setPhoneView('list');
  }, [activePaneId, panes, sessionIndex]);

  const openTerminal = useCallback(
    (session: string, title: string) => openPane({ kind: 'terminal', id: session, title, session }),
    [openPane],
  );

  const handleSelectWorktree = useCallback((project: string, worktree: string) => {
    setSelected({ project, worktree });
    setMenu(null);
  }, []);

  // The phone's card header selects and opens the sheet in one tap; the desktop keeps them apart.
  const handleOpenActions = useCallback((project: string, worktree: string) => {
    setSelected({ project, worktree });
    setSheet({ project, worktree });
  }, []);

  const handleOpenSession = useCallback(
    (session: SessionNode, label: string) => {
      if (session.project && session.worktree) {
        setSelected({ project: session.project, worktree: session.worktree });
        openTerminal(session.tmux_session, paneTitle('terminal', label, session.worktree));
      } else {
        openTerminal(session.tmux_session, unassignedLabel(session));
      }
    },
    [openTerminal],
  );

  const handleOpenDev = useCallback(
    (project: string, worktree: string) => {
      const node = findWorktree(tree, project, worktree);
      if (!node?.dev_app) return;
      setSelected({ project, worktree });
      openTerminal(node.dev_app.session, paneTitle('dev', '', worktree));
    },
    [openTerminal, tree],
  );

  const handleLaunch = useCallback(
    (project: string, worktree: string, launcher: string) => {
      launchSession(project, worktree, launcher)
        .then((session) => {
          openTerminal(session.tmux_session, paneTitle('terminal', launcher, worktree));
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [openTerminal, refresh],
  );

  const openDiff = useCallback(
    (project: string, worktree: string) =>
      openPane({
        kind: 'diff',
        id: `diff:${project}/${worktree}`,
        title: paneTitle('diff', '', worktree),
        project,
        worktree,
      }),
    [openPane],
  );

  const openMarkdown = useCallback(
    (project: string, worktree: string) =>
      openPane({
        kind: 'markdown',
        id: `file:${project}/${worktree}`,
        title: paneTitle('markdown', '', worktree),
        project,
        worktree,
      }),
    [openPane],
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
  // closed session) resolve to nothing and are dropped.
  useEffect(() => {
    const id = pendingSessionId.current;
    if (!id || !tree) return;
    pendingSessionId.current = null; // one shot: an unknown/closed id is dropped, not re-scanned
    const session = allSessions(tree).find((candidate) => candidate.id === id);
    if (!session) return;
    const label = session.worktree
      ? (sessionLabels(findWorktree(tree, session.project, session.worktree)?.sessions ?? []).get(
          session.id,
        ) ?? session.launcher)
      : session.launcher;
    handleOpenSession(session, label);
  }, [handleOpenSession, tree]);

  const handleEndSession = useCallback(
    (tmuxSession: string) => {
      const session = allSessions(tree).find((candidate) => candidate.tmux_session === tmuxSession);
      if (!session) return;
      if (!window.confirm('End this session? Its tmux process will be killed.')) return;
      closeSession(session.id)
        .then(() => {
          close(tmuxSession);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [close, refresh, tree],
  );

  const handleCreateWorktree = useCallback(
    (project: string, branch: string, base: string) => {
      setCreating(true);
      createWorktree(project, branch, base)
        .then((created) => {
          setCreatingWorktree(null);
          setSheet(null);
          setSelected({ project, worktree: created.name });
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)))
        .finally(() => setCreating(false));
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

  const openDev = useCallback(
    (project: string, worktree: string) =>
      startDevApp(project, worktree).then((dev) => {
        openTerminal(dev.session, paneTitle('dev', '', worktree));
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
      const node = findWorktree(tree, project, worktree);
      const sessions = node?.sessions.map((session) => session.tmux_session) ?? [];
      if (node?.dev_app) sessions.push(node.dev_app.session);
      const onTrashed = () => {
        sessions.forEach(close);
        close(`diff:${project}/${worktree}`);
        close(`file:${project}/${worktree}`);
        setSelected((current) =>
          current?.project === project && current.worktree === worktree ? null : current,
        );
        setMenu(null);
        refresh();
      };
      const conflictMessage = (cause: unknown) => {
        const detail = (cause as { detail?: TrashConflict }).detail;
        return detail?.code === 'dev_app_running'
          ? `Cannot trash "${worktree}": its dev app is still running — stop it first.`
          : String(cause);
      };
      trashWorktree(project, worktree)
        .then(onTrashed)
        .catch((cause: unknown) => {
          const detail = (cause as { detail?: TrashConflict }).detail;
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

  const selectedNode = selected ? findWorktree(tree, selected.project, selected.worktree) : null;
  const selectedProject = selected
    ? (tree?.projects.find((project) => project.name === selected.project) ?? null)
    : null;
  const sheetNode = sheet ? findWorktree(tree, sheet.project, sheet.worktree) : null;
  const sheetProject = sheet
    ? (tree?.projects.find((project) => project.name === sheet.project) ?? null)
    : null;
  // Strict lookup, no fallback: when the pane behind activePaneId is gone — ended, closed, or
  // evicted — the phone falls back to the list rather than swapping in whichever pane happens to
  // be first, which would drop the user into another live agent's terminal.
  const activePane = displayPanes.find((pane) => pane.id === activePaneId) ?? null;
  const showPhonePane = phone && phoneView === 'pane' && activePane !== null;

  const contextBar =
    selected && selectedNode ? (
      <ContextBar
        project={selected.project}
        worktree={selectedNode}
        launchers={tree?.launchers ?? []}
        devCapable={selectedProject?.dev ?? false}
        diffOpen={panes.some((pane) => pane.id === `diff:${selected.project}/${selected.worktree}`)}
        fileOpen={panes.some((pane) => pane.id === `file:${selected.project}/${selected.worktree}`)}
        menu={menu}
        onMenu={setMenu}
        onLaunch={(launcher) => handleLaunch(selected.project, selected.worktree, launcher)}
        onStartDev={() => handleStartDev(selected.project, selected.worktree)}
        onStopDev={() => handleStopDev(selected.project, selected.worktree)}
        onOpenDiff={() => openDiff(selected.project, selected.worktree)}
        onOpenFile={() => openMarkdown(selected.project, selected.worktree)}
        onNewWorktree={() => {
          setMenu(null);
          setCreatingWorktree(selected.project);
        }}
        onTrash={() => handleTrash(selected.project, selected.worktree)}
      />
    ) : null;

  const banner = updateReady ? (
    <div className="update-banner" role="status">
      <span>A newer Depot build is ready.</span>
      <button className="quiet-button" onClick={() => window.location.reload()}>
        Reload Depot
      </button>
    </div>
  ) : null;

  const errorStrip = error ? (
    <div className="error-strip" role="alert">
      <span>{error}</span>
      <span className="spacer" />
      <button className="quiet-button" aria-label="Dismiss error" onClick={() => setError(null)}>
        Dismiss
      </button>
    </div>
  ) : null;

  const rail = (
    <Rail
      tree={tree}
      selected={selected}
      openSessions={openSessions}
      offline={events.status === 'offline'}
      onSelectWorktree={handleSelectWorktree}
      onOpenSession={handleOpenSession}
      onOpenDev={handleOpenDev}
      onNewWorktree={setCreatingWorktree}
      onAddProject={() => setAddingProject(true)}
      onReconnect={() => {
        events.reconnect();
        refresh();
      }}
    />
  );

  const newWorktreeForm = creatingWorktree ? (
    <NewWorktreeForm
      project={creatingWorktree}
      creating={creating}
      onSubmit={(branch, base) => handleCreateWorktree(creatingWorktree, branch, base)}
      onCancel={() => setCreatingWorktree(null)}
    />
  ) : null;

  const projectForm = addingProject ? (
    <AddProjectForm onSubmit={handleAddProject} onCancel={() => setAddingProject(false)} />
  ) : null;

  if (phone) {
    // The list is hidden, never unmounted, so returning to it keeps the scroll position; only the
    // active pane renders, while the rest stay in `panes` for the desktop.
    const chrome = activePane?.kind === 'terminal' ? sessionIndex.get(activePane.session) : null;
    const backToList = () => setPhoneView('list');
    return (
      <div className="shell">
        {banner}
        {errorStrip}
        <PhoneList
          tree={tree}
          offline={events.status === 'offline'}
          hidden={showPhonePane}
          onOpenSession={handleOpenSession}
          onOpenActions={handleOpenActions}
          onNewWorktree={setCreatingWorktree}
          onAddProject={() => setAddingProject(true)}
          onReconnect={() => {
            events.reconnect();
            refresh();
          }}
        />
        {showPhonePane ? (
          <PaneGrid
            panes={[activePane]}
            endable={endable}
            onClose={close}
            onEndSession={handleEndSession}
            phone={{
              label: chrome?.label ?? activePane.title,
              worktree: chrome?.worktree ?? '',
              meta: chrome?.meta ?? '',
              onBack: backToList,
            }}
          />
        ) : null}
        {creatingWorktree ? (
          <Sheet label="New worktree" onClose={() => setCreatingWorktree(null)}>
            {newWorktreeForm}
          </Sheet>
        ) : sheet && sheetNode ? (
          <WorktreeSheet
            project={sheet.project}
            worktree={sheetNode}
            launchers={tree?.launchers ?? []}
            devCapable={sheetProject?.dev ?? false}
            onLaunch={(launcher) => handleLaunch(sheet.project, sheet.worktree, launcher)}
            onOpenDev={() => handleOpenDev(sheet.project, sheet.worktree)}
            onStartDev={() => handleStartDev(sheet.project, sheet.worktree)}
            onStopDev={() => handleStopDev(sheet.project, sheet.worktree)}
            onOpenDiff={() => openDiff(sheet.project, sheet.worktree)}
            onOpenFile={() => openMarkdown(sheet.project, sheet.worktree)}
            onNewWorktree={() => setCreatingWorktree(sheet.project)}
            onTrash={() => {
              setSheet(null);
              handleTrash(sheet.project, sheet.worktree);
            }}
            onClose={() => setSheet(null)}
          />
        ) : null}
        {projectForm}
      </div>
    );
  }

  return (
    <div className="shell">
      {rail}
      <div className="stage">
        {banner}
        {contextBar}
        {errorStrip}
        {displayPanes.length > 0 ? (
          <PaneGrid
            panes={displayPanes}
            endable={endable}
            onClose={close}
            onEndSession={handleEndSession}
          />
        ) : (
          <EmptyStage
            project={selected?.project ?? null}
            worktree={selectedNode}
            launchers={tree?.launchers ?? []}
            onLaunch={(launcher) =>
              selected && handleLaunch(selected.project, selected.worktree, launcher)
            }
          />
        )}
      </div>
      {projectForm}
      {newWorktreeForm ? <div className="popover-host">{newWorktreeForm}</div> : null}
    </div>
  );
}
