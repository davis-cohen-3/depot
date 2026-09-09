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
  type WorktreeNode,
} from './api.ts';
import { sessionIdFromPath } from './deeplink.ts';
import {
  allSessions,
  byAge,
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

function sameSelection(a: Selection | null, b: Selection | null): boolean {
  return a?.project === b?.project && a?.worktree === b?.worktree;
}

function terminalPane(session: string, title: string): Pane {
  return { kind: 'terminal', id: session, title, session };
}

// What a freshly selected worktree puts on the stage: its live sessions, newest first, led by
// `pin` — the pane the user explicitly asked for, which must not be the one squeezed out when the
// worktree has more sessions than slots. The cap itself is applied by `replace`, not here.
function worktreeDeck(node: WorktreeNode | null, pin?: Pane): Pane[] {
  const lead = pin ? [pin] : [];
  if (!node) return lead;
  const labels = sessionLabels(node.sessions);
  const sessions = node.sessions
    .filter((session) => session.live && session.tmux_session !== pin?.id)
    .sort((a, b) => byAge(b, a))
    .map((session) =>
      terminalPane(
        session.tmux_session,
        paneTitle('terminal', labels.get(session.id) ?? session.launcher, node.name),
      ),
    );
  return [...lead, ...sessions];
}

// What a batch leaves behind, phrased as the strip reads it: "Skipped 3 with uncommitted
// changes: …". Anything with something to lose is skipped and named — never force-discarded.
type SkipReason = 'uncommitted changes' | 'a running dev app' | 'a live session';

/** One line for what the batch did. A clean sweep says nothing: the rows are simply gone. */
function trashSummary(
  trashed: number,
  skipped: Record<SkipReason, string[]>,
  stopped: { name: string; error: string; remaining: number } | null,
): string | null {
  const reasons = (Object.entries(skipped) as [SkipReason, string[]][]).filter(
    ([, names]) => names.length > 0,
  );
  if (reasons.length === 0 && !stopped) return null;
  const parts = [`Trashed ${trashed}.`];
  for (const [reason, names] of reasons) {
    parts.push(`Skipped ${names.length} with ${reason}: ${names.join(', ')}.`);
  }
  if (stopped) {
    parts.push(`Stopped at ${stopped.name}: ${stopped.error}; ${stopped.remaining} not attempted.`);
  }
  return parts.join(' ');
}

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  // The clock the age labels are read against. Stamped with each tree rather than at render, so
  // one paint's labels all agree and no timer is needed: they move when the tree moves, and
  // minute-level drift between refreshes does not matter at this resolution.
  const [now, setNow] = useState(() => Date.now());
  const [error, setError] = useState<string | null>(null);
  // Hydrated lazily from storage and only ever *painted* through findWorktree below, so a stale
  // depot.selected.v1 resolves to nothing rather than dressing the stage as another worktree.
  const [selected, setSelected] = useState<Selection | null>(readSelection);
  const [menu, setMenu] = useState<ContextMenu>(null);
  const [creatingWorktree, setCreatingWorktree] = useState<string | null>(null);
  const [creating, setCreating] = useState(false);
  const [addingProject, setAddingProject] = useState(false);
  const [phoneView, setPhoneView] = useState<'list' | 'pane'>('list');
  // Select mode is desktop-only, in-memory and deliberately unpersisted: it is a mode you are
  // in for the length of one clean-up, not a setting. Keys are `project/worktree`.
  const [selecting, setSelecting] = useState(false);
  const [checked, setChecked] = useState<ReadonlySet<string>>(() => new Set());
  const [trashing, setTrashing] = useState(false);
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

  // Mirrored so a handler that settles late — a launch that lands after the rail moved on — builds
  // the deck from the tree as it is then, not as it was when it was clicked.
  const treeRef = useRef<TreeData | null>(null);
  // Returns its promise: the bulk-trash summary has to be written *after* the refetch, which
  // clears the error strip on success. Every other caller ignores it.
  const refresh = useCallback(
    () =>
      fetchTree()
        .then((data) => {
          treeRef.current = data;
          setTree(data);
          setNow(Date.now());
          setError(null);
        })
        .catch((cause: unknown) => setError(String(cause))),
    [],
  );

  useEffect(() => {
    void refresh();
  }, [refresh]);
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

  const selectedRef = useRef(selected);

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
    // Storage written before selection owned the stage (or by another tab) can pair a selection
    // with another worktree's panes; those are dropped so the bar and the stage agree from the
    // first paint. With no selection there is no bar to disagree with, and the deck is kept.
    const owner = selectedRef.current
      ? findWorktree(tree, selectedRef.current.project, selectedRef.current.worktree)
      : null;
    const ownedSessions = new Set(owner?.sessions.map((session) => session.tmux_session));
    if (owner?.dev_app) ownedSessions.add(owner.dev_app.session);
    const kept = owner
      ? restored.filter((pane) =>
          pane.kind === 'terminal'
            ? ownedSessions.has(pane.session)
            : sameSelection(selectedRef.current, pane),
        )
      : restored;
    if (kept.length > 0) replace(kept);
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

  // The stage belongs to the selected worktree, so every change of selection goes through here and
  // this is the one place the deck is replaced: a different worktree closes every open pane and
  // opens that worktree's sessions; the same worktree leaves the deck alone. The selection is
  // mirrored in a ref for the same reason as the tree: a launch or trash that lands after the rail
  // moved on must compare against the selection as it is now.
  const selectWorktree = useCallback(
    (next: Selection | null, pin?: Pane) => {
      setMenu(null);
      if (next && sameSelection(selectedRef.current, next)) return;
      selectedRef.current = next;
      setSelected(next);
      const node = next ? findWorktree(treeRef.current, next.project, next.worktree) : null;
      replace(worktreeDeck(node, pin));
    },
    [replace],
  );

  const handleSelectWorktree = useCallback(
    (project: string, worktree: string) => selectWorktree({ project, worktree }),
    [selectWorktree],
  );

  // The phone's card header selects and opens the sheet in one tap; the desktop keeps them apart.
  const handleOpenActions = useCallback(
    (project: string, worktree: string) => {
      selectWorktree({ project, worktree });
      setSheet({ project, worktree });
    },
    [selectWorktree],
  );

  const handleOpenSession = useCallback(
    (session: SessionNode, label: string) => {
      const assigned =
        session.project && session.worktree
          ? { project: session.project, worktree: session.worktree }
          : null;
      const pane = terminalPane(
        session.tmux_session,
        assigned ? paneTitle('terminal', label, session.worktree) : unassignedLabel(session),
      );
      selectWorktree(assigned, pane);
      openPane(pane);
    },
    [openPane, selectWorktree],
  );

  const handleOpenDev = useCallback(
    (project: string, worktree: string) => {
      const node = findWorktree(tree, project, worktree);
      if (!node?.dev_app) return;
      const pane = terminalPane(node.dev_app.session, paneTitle('dev', '', worktree));
      selectWorktree({ project, worktree }, pane);
      openPane(pane);
    },
    [openPane, selectWorktree, tree],
  );

  const handleLaunch = useCallback(
    (project: string, worktree: string, launcher: string) => {
      launchSession(project, worktree, launcher)
        .then((session) => {
          const pane = terminalPane(
            session.tmux_session,
            paneTitle('terminal', launcher, worktree),
          );
          selectWorktree({ project, worktree }, pane);
          openPane(pane);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [openPane, refresh, selectWorktree],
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
          selectWorktree({ project, worktree: created.name });
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)))
        .finally(() => setCreating(false));
    },
    [refresh, selectWorktree],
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
        const pane = terminalPane(dev.session, paneTitle('dev', '', worktree));
        selectWorktree({ project, worktree }, pane);
        openPane(pane);
        refresh();
      }),
    [openPane, refresh, selectWorktree],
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
      const onTrashed = () => {
        if (sameSelection(selectedRef.current, { project, worktree })) selectWorktree(null);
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
    [refresh, selectWorktree],
  );

  const setSelectMode = useCallback((on: boolean) => {
    setSelecting(on);
    // Leaving select mode always clears the set — including Cancel pressed while a loop is still
    // running, which clears the boxes but never aborts the loop (it works from its own targets).
    setChecked(new Set());
  }, []);

  const handleCheck = useCallback((keys: readonly string[], on: boolean) => {
    setChecked((previous) => {
      const next = new Set(previous);
      for (const key of keys) {
        if (on) next.add(key);
        else next.delete(key);
      }
      return next;
    });
  }, []);

  // Bulk trash is this loop over the *existing* per-worktree route and nothing else: no bulk
  // endpoint, no new destructive surface, every daemon guard applying once per worktree in its
  // usual order. `allow_dirty` is never true from here — a batch must not discard work nobody
  // looked at, so a dirty worktree is skipped and named instead.
  const handleTrashChecked = useCallback(() => {
    const current = treeRef.current;
    if (!current || trashing) return;
    const targets = current.projects.flatMap((project) =>
      project.worktrees
        // The same rule the rail applies when it withholds the checkbox, applied again at the
        // call site: a row that lost its checkout between ticking and confirming has no
        // checkbox left to untick, and the 404 it would earn reads as an unexpected failure
        // and would abandon every target behind it.
        .filter((worktree) => !worktree.missing && checked.has(`${project.name}/${worktree.name}`))
        // Named `project/worktree` wherever this loop reports: worktree names repeat across
        // projects, and a bare name in a destroy-or-not dialog would not say which checkout.
        .map((worktree) => ({
          project: project.name,
          node: worktree,
          label: `${project.name}/${worktree.name}`,
        })),
    );
    if (targets.length === 0) return;
    // Every target is named, however many there are: one `Select all stale` click can tick
    // twenty, and nothing may be force-removed without appearing in the one dialog that stands
    // between the click and an irreversible removal.
    const listed = targets.map((target) => target.label).join(', ');
    if (
      !window.confirm(
        `Trash ${targets.length} worktrees? This removes their Git checkouts.\n${listed}`,
      )
    ) {
      return;
    }

    setTrashing(true);
    const skipped: Record<SkipReason, string[]> = {
      'uncommitted changes': [],
      'a running dev app': [],
      'a live session': [],
    };
    let trashed = 0;
    let stopped: { name: string; error: string; remaining: number } | null = null;

    const run = async () => {
      for (const [index, target] of targets.entries()) {
        const { project, node, label } = target;
        // Trashing a worktree kills its sessions by design. That is right for a deliberate
        // single trash and wrong for a batch, so a live agent's worktree never reaches the call.
        if (node.sessions.some((item) => item.state === 'live')) {
          skipped['a live session'].push(label);
          continue;
        }
        try {
          await trashWorktree(project, node.name);
          trashed += 1;
          if (sameSelection(selectedRef.current, { project, worktree: node.name })) {
            selectWorktree(null);
          }
        } catch (cause: unknown) {
          const code = (cause as { detail?: TrashConflict }).detail?.code;
          if (code === 'dirty_worktree') skipped['uncommitted changes'].push(label);
          else if (code === 'dev_app_running') skipped['a running dev app'].push(label);
          else {
            // An archive hook that aborted, or the network: something is wrong that this loop
            // cannot reason about, so it stops rather than grinding through the rest.
            stopped = {
              name: label,
              error: String(cause),
              remaining: targets.length - index - 1,
            };
            break;
          }
        }
      }
    };

    void run().finally(() => {
      setTrashing(false);
      setSelectMode(false);
      const message = trashSummary(trashed, skipped, stopped);
      // After the refetch, not before: a successful refresh clears the strip.
      void refresh().then(() => {
        if (message) setError(message);
      });
    });
  }, [checked, refresh, selectWorktree, setSelectMode, trashing]);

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
      now={now}
      selecting={selecting}
      checked={checked}
      trashing={trashing}
      onSelectMode={setSelectMode}
      onCheck={handleCheck}
      onTrashChecked={handleTrashChecked}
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
            tree={tree}
            now={now}
            onLaunch={(launcher) =>
              selected && handleLaunch(selected.project, selected.worktree, launcher)
            }
            onOpenSession={handleOpenSession}
            onSelectWorktree={handleSelectWorktree}
          />
        )}
      </div>
      {projectForm}
      {newWorktreeForm ? <div className="popover-host">{newWorktreeForm}</div> : null}
    </div>
  );
}
