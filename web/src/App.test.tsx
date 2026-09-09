// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { SessionNode, TrashConflict, Tree as TreeData, WorktreeNode } from './api.ts';

const mocks = vi.hoisted(() => ({
  fetchTree: vi.fn(),
  addProject: vi.fn(),
  launchSession: vi.fn(),
  closeSession: vi.fn(),
  createWorktree: vi.fn(),
  trashWorktree: vi.fn(),
  startDevApp: vi.fn(),
  stopDevApp: vi.fn(),
}));

const eventsMock = vi.hoisted(() => ({
  status: 'online' as 'connecting' | 'online' | 'offline',
  reconnect: vi.fn(),
  // the onTreeChanged the real hook fires on a tree_changed frame, captured so a test can
  // deliver one without a socket
  fireTreeChanged: null as null | (() => void),
}));

const phone = vi.hoisted(() => ({ value: false }));

vi.mock('./api.ts', () => mocks);
vi.mock('./useEvents.ts', () => ({
  useEvents: (onTreeChanged: () => void) => {
    eventsMock.fireTreeChanged = onTreeChanged;
    return { status: eventsMock.status, reconnect: eventsMock.reconnect };
  },
}));
vi.mock('./useIsPhone.ts', () => ({ useIsPhone: () => phone.value }));
// The panes are stubbed, but the phone chrome App hands them is part of App's own contract, so
// the stubs surface it: the back control and the header pieces resolved from the tree.
interface StubPhone {
  label: string;
  worktree: string;
  meta: string;
  onBack: () => void;
}

function BackStub({ onBack }: { onBack: () => void }) {
  return (
    <button aria-label="Back to list" onClick={onBack}>
      back
    </button>
  );
}

vi.mock('./components/TerminalPane.tsx', () => ({
  TerminalPane: ({
    session,
    title,
    onClose,
    onEndSession,
    phone,
  }: {
    session: string;
    title: string;
    onClose: (id: string) => void;
    onEndSession?: () => void;
    phone?: StubPhone;
  }) => (
    <div data-testid="terminal-pane">
      <span>{title}</span>
      <span>{session}</span>
      {phone ? (
        <>
          <span data-testid="pane-chrome">{`${phone.label} | ${phone.worktree} | ${phone.meta}`}</span>
          <BackStub onBack={phone.onBack} />
        </>
      ) : null}
      <button onClick={() => onClose(session)}>close pane {title}</button>
      {onEndSession ? <button onClick={onEndSession}>end session {title}</button> : null}
    </div>
  ),
}));
vi.mock('./components/DiffPane.tsx', () => ({
  DiffPane: ({ title, onBack }: { title: string; onBack?: () => void }) => (
    <div data-testid="diff-pane">
      {title}
      {onBack ? <BackStub onBack={onBack} /> : null}
    </div>
  ),
}));
vi.mock('./components/MarkdownPane.tsx', () => ({
  MarkdownPane: ({ title, onBack }: { title: string; onBack?: () => void }) => (
    <div data-testid="markdown-pane">
      {title}
      {onBack ? <BackStub onBack={onBack} /> : null}
    </div>
  ),
}));

import { App } from './App.tsx';

function session(overrides: Partial<SessionNode> & { id: string }): SessionNode {
  return {
    project: 'depot',
    worktree: 'main',
    tmux_session: `tmux-${overrides.id}`,
    launcher: 'codex',
    provider: 'codex',
    kind: 'agent',
    created_at: '2026-08-03T10:00:00Z',
    closed_at: null,
    last_seen_at: '2026-08-03T10:00:00Z',
    live: true,
    state: 'live',
    ...overrides,
  };
}

function worktree(overrides: Partial<WorktreeNode> & { name: string }): WorktreeNode {
  return {
    path: `/worktrees/${overrides.name}`,
    branch: `feat/${overrides.name}`,
    dirty: false,
    ahead: 0,
    behind: 0,
    // Fresh by default so a fixture worktree is never folded into a stale group by accident;
    // a test that wants staleness passes a date of its own.
    touched_at: new Date().toISOString(),
    missing: false,
    sessions: [],
    dev_app: null,
    ...overrides,
  };
}

const main = worktree({
  name: 'main',
  branch: 'main',
  dirty: true,
  ahead: 1,
  sessions: [session({ id: 'session-1' })],
});
const side = worktree({ name: 'side' });

function treeOf(...worktrees: WorktreeNode[]): TreeData {
  return {
    projects: [{ name: 'depot', repo: '/repo', dev: true, worktrees }],
    unassigned_sessions: [],
    launchers: [
      { name: 'codex', launch: 'codex', provider: 'codex', kind: 'agent' },
      { name: 'shell', launch: 'zsh', provider: null, kind: 'terminal' },
    ],
  };
}

const clone = (): TreeData => treeOf(main, side);

const devRunning = (): TreeData =>
  treeOf(
    worktree({
      name: 'main',
      sessions: [session({ id: 'session-1' })],
      dev_app: { session: 'dev-main', state: 'live', port: 43005 },
    }),
    side,
  );

beforeEach(() => {
  window.localStorage.clear();
  window.history.replaceState({}, '', '/');
  phone.value = false;
  eventsMock.status = 'online';
  vi.clearAllMocks();
  mocks.fetchTree.mockResolvedValue(clone());
});

afterEach(cleanup);

async function renderApp() {
  render(<App />);
  await screen.findByLabelText('Select worktree main');
}

// the title span of every terminal pane on the stage, in deck order
const stageTitles = () =>
  screen.getAllByTestId('terminal-pane').map((pane) => pane.firstElementChild?.textContent);

// the worktree each pane on the stage names in its title, terminal and content panes alike
const stageWorktrees = () =>
  [...document.querySelectorAll('[data-testid$="-pane"]')].map((pane) =>
    (pane.firstChild?.textContent ?? '').split(' · ').pop(),
  );

// four sessions listed out of order on purpose: the daemon does not sort them, the client must
const busy = worktree({
  name: 'busy',
  sessions: (
    [
      ['z', '15:00'],
      ['x', '09:00'],
      ['w', '18:00'],
      ['y', '12:00'],
    ] as const
  ).map(([id, time]) =>
    session({
      id,
      worktree: 'busy',
      tmux_session: `tmux-${id}`,
      created_at: `2026-08-03T${time}:00Z`,
    }),
  ),
});

test('the rail lists worktrees and their sessions; the empty stage lists the live work', async () => {
  await renderApp();
  expect(screen.getByLabelText('Select worktree side')).toBeTruthy();
  expect(screen.getByLabelText('Open session codex in main')).toBeTruthy();
  // With nothing selected the stage is the way in, not a sign telling you to go elsewhere.
  expect(screen.getByLabelText('Open codex · main')).toBeTruthy();
  expect(screen.getByLabelText('Go to side in depot')).toBeTruthy();
  expect(screen.queryByText('Select a worktree')).toBeNull();
});

test('selecting a worktree with no sessions clears the stage to its launch buttons', async () => {
  mocks.launchSession.mockResolvedValue(
    session({ id: 'session-2', worktree: 'side', tmux_session: 'tmux-new', launcher: 'shell' }),
  );
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  expect(screen.getByTestId('terminal-pane')).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Select worktree side'));

  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(screen.getByLabelText('depot / side')).toBeTruthy();
  expect(screen.getByText('Launch a session')).toBeTruthy();
  fireEvent.click(screen.getByLabelText('Launch shell'));
  expect(mocks.launchSession).toHaveBeenCalledWith('depot', 'side', 'shell');
});

test('launching sends only project, worktree and launcher, and adds the pane to the deck', async () => {
  mocks.launchSession.mockResolvedValue(session({ id: 'session-2', tmux_session: 'tmux-new' }));
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  expect(stageTitles()).toEqual(['codex · main']);

  fireEvent.click(screen.getByLabelText('Launch'));
  fireEvent.click(screen.getByLabelText('Launch codex'));

  await waitFor(() => expect(screen.getByText('tmux-new')).toBeTruthy());
  expect(mocks.launchSession).toHaveBeenCalledWith('depot', 'main', 'codex');
  expect(stageTitles()).toEqual(['codex · main', 'codex · main']);
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
});

test('a session row click shows its session and selects the worktree', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  expect(screen.getByTestId('terminal-pane')).toBeTruthy();
  expect(screen.getByText('codex · main')).toBeTruthy();
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
});

test('clicking an open session row never closes it', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  expect(screen.getAllByTestId('terminal-pane')).toHaveLength(1);
});

test('selecting another worktree replaces the stage with its sessions, newest first', async () => {
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  expect(stageTitles()).toEqual(['codex · main']);

  fireEvent.click(screen.getByLabelText('Select worktree busy'));

  expect(screen.getByLabelText('depot / busy')).toBeTruthy();
  expect(stageTitles()).toEqual(['codex 4 · busy', 'codex 3 · busy', 'codex 2 · busy']);
});

test('re-selecting the selected worktree leaves the deck alone', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByText('Diff'));
  expect(screen.getByTestId('diff-pane')).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Select worktree main'));

  expect(stageTitles()).toEqual(['codex · main']);
  expect(screen.getByTestId('diff-pane')).toBeTruthy();
});

test('the context bar and every pane on the stage name the same worktree', async () => {
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByText('Diff'));
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(stageWorktrees()).toEqual(['main', 'main']);

  fireEvent.click(screen.getByLabelText('Select worktree busy'));
  expect(screen.getByLabelText('depot / busy')).toBeTruthy();
  expect(stageWorktrees()).toEqual(['busy', 'busy', 'busy']);

  fireEvent.click(screen.getByLabelText('Select worktree main'));
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(stageWorktrees()).toEqual(['main']);
});

test('a session row click in another worktree keeps that session among its newest', async () => {
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));

  fireEvent.click(screen.getByLabelText('Open session codex 1 in busy'));

  expect(screen.getByLabelText('depot / busy')).toBeTruthy();
  expect(stageTitles()).toEqual(['codex 1 · busy', 'codex 4 · busy', 'codex 3 · busy']);
});

test('a second unassigned session shows only its own pane', async () => {
  mocks.fetchTree.mockResolvedValue({
    ...clone(),
    unassigned_sessions: ['u1', 'u2'].map((id) =>
      session({ id, project: '', worktree: '', tmux_session: `tmux-${id}`, launcher: 'shell' }),
    ),
  });
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session shell · tmux-u1'));

  fireEvent.click(screen.getByLabelText('Open session shell · tmux-u2'));

  expect(stageTitles()).toEqual(['shell · tmux-u2']);
});

test('a fourth pane evicts the oldest of three', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({
        name: 'main',
        sessions: ['a', 'b', 'c', 'd'].map((id) =>
          session({ id, tmux_session: `tmux-${id}`, launcher: 'codex' }),
        ),
      }),
    ),
  );
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  expect(stageTitles()).toEqual(['codex 4 · main', 'codex 3 · main', 'codex 2 · main']);

  fireEvent.click(screen.getByLabelText('Open session codex 1 in main'));

  expect(stageTitles()).toEqual(['codex 3 · main', 'codex 2 · main', 'codex 1 · main']);
});

test('the dev badge of another worktree switches to it and opens the dev pane', async () => {
  mocks.fetchTree.mockResolvedValue(devRunning());
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree side'));
  expect(screen.getByLabelText('depot / side')).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Open dev app in main'));

  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(stageTitles()).toEqual(['dev · main', 'codex · main']);
});

test('an unassigned session clears the selection and shows only its pane', async () => {
  mocks.fetchTree.mockResolvedValue({
    ...clone(),
    unassigned_sessions: [
      session({ id: 'u', project: '', worktree: '', tmux_session: 'tmux-u', launcher: 'shell' }),
    ],
  });
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  expect(stageTitles()).toEqual(['codex · main']);

  fireEvent.click(screen.getByLabelText('Open session shell · tmux-u'));

  expect(screen.queryByLabelText(/^depot \//)).toBeNull();
  expect(stageTitles()).toEqual(['shell · tmux-u']);
});

test('duplicate launchers are ordinalled in created_at order', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({
        name: 'main',
        sessions: [
          session({ id: 'late', tmux_session: 'tmux-late', created_at: '2026-08-03T12:00:00Z' }),
          session({ id: 'early', tmux_session: 'tmux-early', created_at: '2026-08-03T09:00:00Z' }),
        ],
      }),
    ),
  );
  await renderApp();
  expect(screen.getByLabelText('Open session codex 1 in main')).toBeTruthy();
  expect(screen.getByLabelText('Open session codex 2 in main')).toBeTruthy();
});

test('diff and file panes open from the context bar', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByText('Diff'));
  fireEvent.click(screen.getByText('File'));
  expect(screen.getByTestId('diff-pane').textContent).toBe('diff · main');
  expect(screen.getByTestId('markdown-pane').textContent).toBe('file · main');
  expect(screen.getByText('Diff').className).toContain('active');
});

test('the dev app starts, opens its pane, and stops again', async () => {
  mocks.fetchTree.mockResolvedValueOnce(clone()).mockResolvedValue(devRunning());
  mocks.startDevApp.mockResolvedValue({ session: 'dev-main', port: 43005, state: 'live' });
  mocks.stopDevApp.mockResolvedValue(undefined);
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByText('Start dev'));

  await waitFor(() => expect(screen.getByText('dev · main')).toBeTruthy());
  expect(mocks.startDevApp).toHaveBeenCalledWith('depot', 'main');

  await waitFor(() => expect(screen.getByText('Stop dev')).toBeTruthy());
  fireEvent.click(screen.getByText('Stop dev'));
  expect(mocks.stopDevApp).toHaveBeenCalledWith('depot', 'main');
});

test('a single-instance conflict offers to swap the running worktree', async () => {
  const conflict = Object.assign(new Error('conflict'), {
    detail: { reason: 'single_instance', running_worktree: 'side' },
  });
  mocks.startDevApp.mockRejectedValueOnce(conflict);
  mocks.startDevApp.mockResolvedValue({ session: 'dev-main', port: 43005, state: 'live' });
  mocks.stopDevApp.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByText('Start dev'));

  await waitFor(() => expect(mocks.stopDevApp).toHaveBeenCalledWith('depot', 'side'));
  expect(confirm).toHaveBeenCalledWith('Stop side and start main?');
  confirm.mockRestore();
});

test('the dev badge opens the dev pane without starting anything', async () => {
  mocks.fetchTree.mockResolvedValue(devRunning());
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open dev app in main'));
  expect(screen.getByText('dev · main')).toBeTruthy();
  expect(mocks.startDevApp).not.toHaveBeenCalled();
});

test('a dev pane offers no End session', async () => {
  mocks.fetchTree.mockResolvedValue(devRunning());
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open dev app in main'));
  expect(screen.queryByText('end session dev · main')).toBeNull();
});

test('End session confirms, closes the session, and drops the pane', async () => {
  mocks.closeSession.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByText('end session codex · main'));

  await waitFor(() => expect(screen.queryByTestId('terminal-pane')).toBeNull());
  expect(confirm).toHaveBeenCalledWith('End this session? Its tmux process will be killed.');
  expect(mocks.closeSession).toHaveBeenCalledWith('session-1');
  confirm.mockRestore();
});

test('Close pane drops the pane and never ends the session', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByText('close pane codex · main'));
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(mocks.closeSession).not.toHaveBeenCalled();
});

test('a new worktree is created with a base and becomes the selection', async () => {
  mocks.createWorktree.mockResolvedValue({
    project: 'depot',
    name: 'thing',
    path: '/worktrees/thing',
    branch: 'feat/thing',
    missing: false,
  });
  const created = treeOf(main, side, worktree({ name: 'thing' }));
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByLabelText('New worktree in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/thing' } });
  fireEvent.change(screen.getByLabelText('base'), { target: { value: 'origin/dev' } });
  mocks.fetchTree.mockResolvedValue(created);
  fireEvent.click(screen.getByText('Create'));

  await waitFor(() => expect(screen.getByLabelText('depot / thing')).toBeTruthy());
  expect(mocks.createWorktree).toHaveBeenCalledWith('depot', 'feat/thing', 'origin/dev');
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(screen.getByText('Launch a session')).toBeTruthy();
});

test('a new worktree without a base leaves the base to the daemon', async () => {
  mocks.createWorktree.mockResolvedValue({
    project: 'depot',
    name: 'thing',
    path: '/worktrees/thing',
    branch: 'feat/thing',
    missing: false,
  });
  await renderApp();
  fireEvent.click(screen.getByLabelText('New worktree in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/thing' } });
  fireEvent.click(screen.getByText('Create'));
  await waitFor(() => expect(mocks.createWorktree).toHaveBeenCalledWith('depot', 'feat/thing', ''));
});

test('trash confirms, closes the worktree panes, and clears the selection', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  const emptied = treeOf(side);

  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByLabelText('More actions'));
  mocks.fetchTree.mockResolvedValue(emptied);
  fireEvent.click(screen.getByText('Trash main'));

  await waitFor(() => expect(screen.queryByTestId('terminal-pane')).toBeNull());
  expect(mocks.trashWorktree).toHaveBeenCalledWith('depot', 'main');
  expect(screen.queryByLabelText('depot / main')).toBeNull();
  await waitFor(() => expect(screen.getByLabelText('Go to side in depot')).toBeTruthy());
  confirm.mockRestore();
});

test('trash closes the worktree dev, diff and file panes too', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({ name: 'main', dev_app: { session: 'dev-main', state: 'live', port: 43005 } }),
      side,
    ),
  );

  await renderApp();
  fireEvent.click(screen.getByLabelText('Open dev app in main'));
  fireEvent.click(screen.getByText('Diff'));
  fireEvent.click(screen.getByText('File'));
  expect(stageTitles()).toEqual(['dev · main']);
  expect(screen.getByTestId('diff-pane')).toBeTruthy();
  expect(screen.getByTestId('markdown-pane')).toBeTruthy();

  mocks.fetchTree.mockResolvedValue(treeOf(side));
  fireEvent.click(screen.getByLabelText('More actions'));
  fireEvent.click(screen.getByText('Trash main'));

  await waitFor(() => expect(screen.queryByTestId('terminal-pane')).toBeNull());
  expect(screen.queryByTestId('diff-pane')).toBeNull();
  expect(screen.queryByTestId('markdown-pane')).toBeNull();
  confirm.mockRestore();
});

test('a dirty worktree asks a second time before discarding changes', async () => {
  const dirty = Object.assign(new Error('conflict'), {
    detail: {
      code: 'dirty_worktree',
      dirty: true,
      message: 'uncommitted changes',
    } satisfies TrashConflict,
  });
  mocks.trashWorktree.mockRejectedValueOnce(dirty);
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('More actions'));
  fireEvent.click(screen.getByText('Trash main'));

  await waitFor(() => expect(mocks.trashWorktree).toHaveBeenCalledWith('depot', 'main', true));
  expect(confirm).toHaveBeenCalledWith(
    '"main" has uncommitted changes. Trash it anyway and discard them?',
  );
  confirm.mockRestore();
});

test('a running dev app blocks trash with a readable message', async () => {
  const running = Object.assign(new Error('conflict'), {
    detail: { code: 'dev_app_running', session: 'dev-main' } satisfies TrashConflict,
  });
  mocks.trashWorktree.mockRejectedValue(running);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('More actions'));
  fireEvent.click(screen.getByText('Trash main'));

  const alert = await screen.findByRole('alert');
  expect(alert.textContent).toContain('its dev app is still running');
  fireEvent.click(screen.getByLabelText('Dismiss error'));
  expect(screen.queryByRole('alert')).toBeNull();
  confirm.mockRestore();
});

test('a confirmation_required conflict surfaces without a second trash attempt', async () => {
  const needsConfirm = Object.assign(new Error('/api/worktrees conflict: confirmation_required'), {
    detail: {
      code: 'confirmation_required',
      project: 'depot',
      worktree: 'main',
    } satisfies TrashConflict,
  });
  mocks.trashWorktree.mockRejectedValue(needsConfirm);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('More actions'));
  fireEvent.click(screen.getByText('Trash main'));

  const alert = await screen.findByRole('alert');
  expect(alert.textContent).toContain('confirmation_required');
  // only the dirty conflict retries; every other shape is reported as-is
  expect(mocks.trashWorktree).toHaveBeenCalledTimes(1);
  confirm.mockRestore();
});

test('a trash that resolves after the rail moved on leaves the new selection alone', async () => {
  let finishTrash!: () => void;
  mocks.trashWorktree.mockReturnValue(
    new Promise<void>((resolve) => {
      finishTrash = resolve;
    }),
  );
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('More actions'));
  fireEvent.click(screen.getByText('Trash main'));
  fireEvent.click(screen.getByLabelText('Select worktree busy'));
  expect(stageWorktrees()).toEqual(['busy', 'busy', 'busy']);

  mocks.fetchTree.mockResolvedValue(treeOf(busy));
  await act(async () => {
    finishTrash();
  });

  expect(screen.getByLabelText('depot / busy')).toBeTruthy();
  expect(stageWorktrees()).toEqual(['busy', 'busy', 'busy']);
  confirm.mockRestore();
});

test('a launch that lands after the rail moved on follows its own worktree', async () => {
  let finishLaunch!: (launched: SessionNode) => void;
  mocks.launchSession.mockReturnValue(
    new Promise<SessionNode>((resolve) => {
      finishLaunch = resolve;
    }),
  );
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('Launch'));
  fireEvent.click(screen.getByLabelText('Launch shell'));
  fireEvent.click(screen.getByLabelText('Select worktree busy'));
  expect(stageWorktrees()).toEqual(['busy', 'busy', 'busy']);

  await act(async () => {
    finishLaunch(session({ id: 'session-2', tmux_session: 'tmux-new', launcher: 'shell' }));
  });

  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(stageTitles()).toEqual(['shell · main', 'codex · main']);
});

test('a Start dev that lands after the rail moved on follows its own worktree', async () => {
  let finishStart!: (dev: { session: string; port: number; state: string }) => void;
  mocks.startDevApp.mockReturnValue(
    new Promise((resolve) => {
      finishStart = resolve;
    }),
  );
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByText('Start dev'));
  fireEvent.click(screen.getByLabelText('Select worktree busy'));
  expect(stageWorktrees()).toEqual(['busy', 'busy', 'busy']);

  mocks.fetchTree.mockResolvedValue(devRunning());
  await act(async () => {
    finishStart({ session: 'dev-main', port: 43005, state: 'live' });
  });

  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(stageTitles()).toEqual(['dev · main', 'codex · main']);
});

test('a launch that lands after a tree refresh builds the deck from the current tree', async () => {
  let finishLaunch!: (launched: SessionNode) => void;
  mocks.launchSession.mockReturnValue(
    new Promise<SessionNode>((resolve) => {
      finishLaunch = resolve;
    }),
  );
  const early = session({ id: 'c1', tmux_session: 'tmux-c1', created_at: '2026-08-03T10:00:00Z' });
  const late = session({ id: 'c2', tmux_session: 'tmux-c2', created_at: '2026-08-03T11:00:00Z' });
  mocks.fetchTree.mockResolvedValue(
    treeOf(worktree({ name: 'main', sessions: [early, late] }), side),
  );

  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('Launch'));
  fireEvent.click(screen.getByLabelText('Launch shell'));

  // codex 2 ends elsewhere while the launch is pending, then the rail moves on
  mocks.fetchTree.mockResolvedValue(treeOf(worktree({ name: 'main', sessions: [early] }), side));
  await act(async () => {
    eventsMock.fireTreeChanged?.();
  });
  await waitFor(() => expect(screen.queryByLabelText('Open session codex 2 in main')).toBeNull());
  fireEvent.click(screen.getByLabelText('Select worktree side'));

  await act(async () => {
    finishLaunch(session({ id: 'session-2', tmux_session: 'tmux-new', launcher: 'shell' }));
  });

  expect(stageTitles()).toEqual(['shell · main', 'codex · main']);
});

test('a worktree whose sessions are all dead opens no panes', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      main,
      worktree({
        name: 'side',
        sessions: [session({ id: 'gone', worktree: 'side', live: false, state: 'missing' })],
      }),
    ),
  );
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));

  fireEvent.click(screen.getByLabelText('Select worktree side'));

  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(screen.getByText('Launch a session')).toBeTruthy();
});

test('a missing worktree disables every action but New worktree', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      main,
      worktree({ name: 'side', missing: true, path: null, branch: null, dirty: null, ahead: null }),
    ),
  );
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  fireEvent.click(screen.getByLabelText('Select worktree side'));
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(screen.getByRole('heading', { name: 'checkout missing' })).toBeTruthy();
  expect((screen.getByLabelText('Launch') as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByText('Diff') as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByLabelText('More actions'));
  expect((screen.getByText('New worktree in depot') as HTMLButtonElement).disabled).toBe(false);
});

test('a deep link opens its session and selects the worktree', async () => {
  window.history.replaceState({}, '', '/session/session-1');
  await renderApp();
  await waitFor(() => expect(screen.getByTestId('terminal-pane')).toBeTruthy());
  expect(screen.getByText('codex · main')).toBeTruthy();
  expect(screen.getByText('depot / main')).toBeTruthy();
  expect(window.location.pathname).toBe('/');
});

test('a deep link into another worktree replaces the restored deck with that worktree', async () => {
  window.localStorage.setItem(
    'depot.selected.v1',
    JSON.stringify({ project: 'depot', worktree: 'busy' }),
  );
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'tmux-w', title: 'codex 4 · busy', session: 'tmux-w' },
    ]),
  );
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));
  window.history.replaceState({}, '', '/session/session-1');

  await renderApp();

  await waitFor(() => expect(screen.getByLabelText('depot / main')).toBeTruthy());
  expect(stageTitles()).toEqual(['codex · main']);
});

test('the selection round-trips through localStorage', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree side'));
  await waitFor(() =>
    expect(window.localStorage.getItem('depot.selected.v1')).toBe(
      JSON.stringify({ project: 'depot', worktree: 'side' }),
    ),
  );
  cleanup();
  await renderApp();
  await waitFor(() => expect(screen.getByLabelText('depot / side')).toBeTruthy());
});

test('a stored selection whose worktree is gone is dropped', async () => {
  window.localStorage.setItem(
    'depot.selected.v1',
    JSON.stringify({ project: 'depot', worktree: 'vanished' }),
  );
  await renderApp();
  // No context bar and no panes: the stage falls back to the no-selection view.
  expect(screen.queryByLabelText('depot / vanished')).toBeNull();
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(screen.getByLabelText('Go to side in depot')).toBeTruthy();
});

test('a stored pane whose session died is not restored', async () => {
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'tmux-dead', title: 'dead', session: 'tmux-dead' },
      { kind: 'terminal', id: 'tmux-session-1', title: 'codex', session: 'tmux-session-1' },
    ]),
  );
  await renderApp();
  await waitFor(() => expect(screen.getAllByTestId('terminal-pane')).toHaveLength(1));
  expect(screen.getByText('codex · main')).toBeTruthy();
});

test('a restored deck is trimmed to the panes of the stored selection', async () => {
  window.localStorage.setItem(
    'depot.selected.v1',
    JSON.stringify({ project: 'depot', worktree: 'main' }),
  );
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'tmux-w', title: 'codex 4 · busy', session: 'tmux-w' },
      { kind: 'terminal', id: 'tmux-session-1', title: 'codex', session: 'tmux-session-1' },
      {
        kind: 'diff',
        id: 'diff:depot/busy',
        title: 'diff · busy',
        project: 'depot',
        worktree: 'busy',
      },
    ]),
  );
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));

  await renderApp();

  await waitFor(() => expect(stageTitles()).toEqual(['codex · main']));
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(screen.queryByTestId('diff-pane')).toBeNull();
});

test('a restored deck with no stored selection is kept as it was', async () => {
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'tmux-w', title: 'codex 4 · busy', session: 'tmux-w' },
    ]),
  );
  mocks.fetchTree.mockResolvedValue(treeOf(main, busy));

  await renderApp();

  await waitFor(() => expect(stageTitles()).toEqual(['codex 4 · busy']));
  expect(screen.queryByLabelText(/^depot \//)).toBeNull();
});

test('a restored deck survives re-selecting its worktree', async () => {
  window.localStorage.setItem(
    'depot.selected.v1',
    JSON.stringify({ project: 'depot', worktree: 'main' }),
  );
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'tmux-session-1', title: 'codex', session: 'tmux-session-1' },
      {
        kind: 'diff',
        id: 'diff:depot/main',
        title: 'diff · main',
        project: 'depot',
        worktree: 'main',
      },
    ]),
  );
  await renderApp();
  await waitFor(() => expect(screen.getByTestId('diff-pane')).toBeTruthy());
  expect(stageTitles()).toEqual(['codex · main']);

  fireEvent.click(screen.getByLabelText('Select worktree main'));

  expect(screen.getByTestId('diff-pane')).toBeTruthy();
  expect(stageTitles()).toEqual(['codex · main']);
});

test('a stored dev pane is restored while its dev app is live', async () => {
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'dev-main', title: 'dev · main', session: 'dev-main' },
    ]),
  );
  mocks.fetchTree.mockResolvedValue(devRunning());
  await renderApp();
  await waitFor(() => expect(screen.getByTestId('terminal-pane')).toBeTruthy());
  expect(screen.getByText('dev · main')).toBeTruthy();
});

test('a stored dev pane whose dev app exited is not restored', async () => {
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'dev-main', title: 'dev · main', session: 'dev-main' },
    ]),
  );
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({
        name: 'main',
        sessions: [session({ id: 'session-1' })],
        dev_app: { session: 'dev-main', state: 'exited', port: null },
      }),
      side,
    ),
  );
  await renderApp();
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
});

test('offline shows the reconnect control and refetches on demand', async () => {
  eventsMock.status = 'offline';
  await renderApp();
  expect(screen.getByText('offline')).toBeTruthy();
  mocks.fetchTree.mockClear();
  fireEvent.click(screen.getByText('Reconnect'));
  expect(eventsMock.reconnect).toHaveBeenCalled();
  await waitFor(() => expect(mocks.fetchTree).toHaveBeenCalled());
});

test('a project is registered from the rail header', async () => {
  mocks.addProject.mockResolvedValue({ name: 'new' });
  await renderApp();
  fireEvent.click(screen.getByRole('button', { name: 'Add project' }));
  fireEvent.change(screen.getByLabelText('project name'), { target: { value: 'new' } });
  fireEvent.change(screen.getByLabelText('local repository'), {
    target: { value: '/repo/new' },
  });
  fireEvent.click(screen.getByText('Add local project'));
  await waitFor(() => expect(mocks.addProject).toHaveBeenCalled());
  expect(mocks.addProject.mock.lastCall?.[0]).toMatchObject({
    name: 'new',
    source: { kind: 'local', path: '/repo/new' },
  });
});

test('a tree fetch failure surfaces in the error strip', async () => {
  mocks.fetchTree.mockRejectedValue(new Error('daemon down'));
  render(<App />);
  const alert = await screen.findByRole('alert');
  expect(alert.textContent).toContain('daemon down');
});

async function renderPhoneApp() {
  phone.value = true;
  render(<App />);
  await screen.findByLabelText('Actions for main');
}

const listElement = () => document.querySelector('.phone-list');

test('a session row opens full-screen and back returns to the very same list element', async () => {
  await renderPhoneApp();
  const list = listElement();
  expect(list).toBeTruthy();
  expect(screen.queryByTestId('terminal-pane')).toBeNull();

  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  expect(within(screen.getByTestId('terminal-pane')).getByText('codex · main')).toBeTruthy();
  expect(listElement()).toBe(list);
  expect(list?.hasAttribute('hidden')).toBe(true);

  fireEvent.click(screen.getByLabelText('Back to list'));
  expect(listElement()).toBe(list);
  expect(list?.hasAttribute('hidden')).toBe(false);
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
});

test('the phone pane header is dressed from the tree, not from the pane record', async () => {
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Open session codex in main'));

  expect(screen.getByTestId('pane-chrome').textContent).toBe('codex | main | depot · main');
});

test('Close pane returns to the list and never ends the session', async () => {
  await renderPhoneApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));

  fireEvent.click(screen.getByText('close pane codex · main'));

  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  expect(listElement()?.hasAttribute('hidden')).toBe(false);
  expect(mocks.closeSession).not.toHaveBeenCalled();
});

test('a card header opens the sheet and a launcher lands in the pane', async () => {
  mocks.launchSession.mockResolvedValue({ tmux_session: 'tmux-new' });
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Actions for main'));
  expect(screen.getByRole('dialog', { name: 'main actions' })).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Launch shell'));
  await waitFor(() => expect(mocks.launchSession).toHaveBeenCalledWith('depot', 'main', 'shell'));
  await waitFor(() => expect(screen.getByTestId('terminal-pane')).toBeTruthy());
  expect(screen.queryByRole('dialog')).toBeNull();
  expect(listElement()?.hasAttribute('hidden')).toBe(true);
});

test('an empty worktree reaches the same sheet through Launch a session', async () => {
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Launch a session in side'));

  expect(screen.getByRole('dialog', { name: 'side actions' })).toBeTruthy();
});

test('the sheet starts the dev app and opens its pane', async () => {
  mocks.startDevApp.mockResolvedValue({ session: 'dev-main', port: 43005 });
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByText('Start dev app'));

  await waitFor(() => expect(mocks.startDevApp).toHaveBeenCalledWith('depot', 'main'));
  await waitFor(() =>
    expect(within(screen.getByTestId('terminal-pane')).getByText('dev · main')).toBeTruthy(),
  );
});

test('a running dev app opens from its row and stops from the button beside it', async () => {
  mocks.fetchTree.mockResolvedValue(devRunning());
  mocks.stopDevApp.mockResolvedValue(undefined);
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByLabelText('Open dev app in main'));
  expect(within(screen.getByTestId('terminal-pane')).getByText('dev · main')).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Back to list'));
  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByText('Stop'));

  await waitFor(() => expect(mocks.stopDevApp).toHaveBeenCalledWith('depot', 'main'));
});

test('diff and file open full-screen from the sheet, each with a way back', async () => {
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByText('Diff'));
  expect(screen.getByTestId('diff-pane')).toBeTruthy();
  fireEvent.click(screen.getByLabelText('Back to list'));
  expect(listElement()?.hasAttribute('hidden')).toBe(false);

  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByText('File'));
  expect(screen.getByTestId('markdown-pane')).toBeTruthy();
  expect(screen.getByLabelText('Back to list')).toBeTruthy();
});

test('New worktree replaces the action list with the form, and cancel brings it back', async () => {
  await renderPhoneApp();
  fireEvent.click(screen.getByLabelText('Actions for main'));

  fireEvent.click(screen.getByText('New worktree'));
  expect(screen.queryByRole('dialog', { name: 'main actions' })).toBeNull();
  expect(screen.getByRole('form', { name: 'New worktree in depot' })).toBeTruthy();

  fireEvent.click(screen.getByText('Cancel'));
  expect(screen.getByRole('dialog', { name: 'main actions' })).toBeTruthy();
});

test('the project row opens the new-worktree form on its own', async () => {
  mocks.createWorktree.mockResolvedValue({ name: 'feat/x' });
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('New worktree in depot'));
  expect(screen.queryByRole('dialog', { name: 'main actions' })).toBeNull();
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/x' } });
  fireEvent.click(screen.getByText('Create'));

  await waitFor(() => expect(mocks.createWorktree).toHaveBeenCalledWith('depot', 'feat/x', ''));
  await waitFor(() => expect(screen.queryByRole('form')).toBeNull());
});

test('trash closes the sheet before it asks', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  mocks.trashWorktree.mockResolvedValue(undefined);
  await renderPhoneApp();

  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByText('Trash main'));

  expect(screen.queryByRole('dialog')).toBeNull();
  await waitFor(() => expect(mocks.trashWorktree).toHaveBeenCalledWith('depot', 'main'));
  confirm.mockRestore();
});

test('trash from the sheet clears the selection the sheet was opened for', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  mocks.trashWorktree.mockResolvedValue(undefined);
  await renderPhoneApp();
  fireEvent.click(screen.getByLabelText('Actions for main'));
  await waitFor(() =>
    expect(window.localStorage.getItem('depot.selected.v1')).toBe(
      JSON.stringify({ project: 'depot', worktree: 'main' }),
    ),
  );

  mocks.fetchTree.mockResolvedValue(treeOf(side));
  fireEvent.click(screen.getByText('Trash main'));

  await waitFor(() => expect(window.localStorage.getItem('depot.selected.v1')).toBe('null'));
  confirm.mockRestore();
});

test('a deep link lands straight in pane view', async () => {
  phone.value = true;
  window.history.replaceState({}, '', '/session/session-1');
  render(<App />);

  await waitFor(() => expect(screen.getByTestId('terminal-pane')).toBeTruthy());
  expect(listElement()?.hasAttribute('hidden')).toBe(true);
});

test('the phone carries neither the rail nor the desktop context bar', async () => {
  await renderPhoneApp();

  expect(screen.queryByLabelText('Select worktree main')).toBeNull();
  expect(screen.queryByLabelText('depot / main')).toBeNull();
  expect(document.querySelector('.rail')).toBeNull();
});

test('ending the session shown full-screen returns to the list, never another session', async () => {
  mocks.closeSession.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({
        name: 'main',
        sessions: [
          session({ id: 'a', tmux_session: 'tmux-a', created_at: '2026-08-03T09:00:00Z' }),
          session({ id: 'b', tmux_session: 'tmux-b', created_at: '2026-08-03T12:00:00Z' }),
        ],
      }),
    ),
  );
  await renderPhoneApp();

  // open both, so the deck still holds one after the other ends
  fireEvent.click(screen.getByLabelText('Open session codex 1 in main'));
  fireEvent.click(screen.getByLabelText('Back to list'));
  fireEvent.click(screen.getByLabelText('Open session codex 2 in main'));
  expect(within(screen.getByTestId('terminal-pane')).getByText('codex 2 · main')).toBeTruthy();

  fireEvent.click(screen.getByText('end session codex 2 · main'));
  await waitFor(() => expect(mocks.closeSession).toHaveBeenCalledWith('b'));

  // the remaining pane belongs to a different session — it must not be swapped in silently
  await waitFor(() => expect(listElement()?.hasAttribute('hidden')).toBe(false));
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
  confirm.mockRestore();
});

test('a tree refresh that drops the shown session returns to the list', async () => {
  await renderPhoneApp();
  fireEvent.click(screen.getByLabelText('Open session codex in main'));
  expect(screen.getByTestId('terminal-pane')).toBeTruthy();

  // the session ends somewhere else — another device, or the desktop — so the daemon's next
  // tree simply no longer carries it
  mocks.fetchTree.mockResolvedValue(treeOf(worktree({ name: 'main' }), side));
  await act(async () => {
    eventsMock.fireTreeChanged?.();
  });

  await waitFor(() => expect(listElement()?.hasAttribute('hidden')).toBe(false));
  expect(screen.queryByTestId('terminal-pane')).toBeNull();
});

test('a session opened before the tree knows it is not mistaken for one that ended', async () => {
  mocks.launchSession.mockResolvedValue({ tmux_session: 'tmux-new' });
  await renderPhoneApp();
  fireEvent.click(screen.getByLabelText('Actions for main'));
  fireEvent.click(screen.getByLabelText('Launch shell'));
  await waitFor(() => expect(screen.getByTestId('terminal-pane')).toBeTruthy());

  // the daemon's tree refreshes twice and still does not carry the new session
  await act(async () => {
    eventsMock.fireTreeChanged?.();
  });
  await act(async () => {
    eventsMock.fireTreeChanged?.();
  });

  expect(screen.getByTestId('terminal-pane')).toBeTruthy();
  expect(listElement()?.hasAttribute('hidden')).toBe(true);
});

// ── bulk trash ─────────────────────────────────────────────────────────────────────────────
// The one destructive path, driven from the client. Every assertion here is about a guard.

const OLD = '2026-01-01T00:00:00Z';
const conflict = (code: string) =>
  Object.assign(new Error(`conflict: ${code}`), { detail: { code } });

// four stale worktrees plus `main`, which has a live session and is never stale
const cluttered = (): TreeData =>
  treeOf(
    main,
    worktree({ name: 'abuja', touched_at: OLD }),
    worktree({ name: 'asuncion', touched_at: OLD }),
    worktree({ name: 'lisbon', touched_at: OLD }),
    worktree({ name: 'post-g3', touched_at: OLD }),
  );

async function enterSelectMode(tree: TreeData = cluttered()) {
  mocks.fetchTree.mockResolvedValue(tree);
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktrees'));
}

test('select all stale then trash calls the per-worktree route once each, never allow_dirty', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await enterSelectMode();

  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  expect(screen.getByText('4 selected')).toBeTruthy();
  fireEvent.click(screen.getByLabelText('Trash 4 worktrees'));

  await waitFor(() => expect(mocks.trashWorktree).toHaveBeenCalledTimes(4));
  // Rail order, and the second argument is left at its default: `allow_dirty` is never true.
  expect(mocks.trashWorktree.mock.calls).toEqual([
    ['depot', 'abuja'],
    ['depot', 'asuncion'],
    ['depot', 'lisbon'],
    ['depot', 'post-g3'],
  ]);
  expect(confirm).toHaveBeenCalledWith(
    'Trash 4 worktrees? This removes their Git checkouts.\n' +
      'depot/abuja, depot/asuncion, depot/lisbon, depot/post-g3',
  );
  confirm.mockRestore();
});

test('a clean sweep leaves select mode, refreshes once, and says nothing', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  const before = mocks.fetchTree.mock.calls.length;

  fireEvent.click(screen.getByLabelText('Trash 4 worktrees'));

  await waitFor(() => expect(screen.queryByText('4 selected')).toBeNull());
  expect(screen.queryByLabelText('Trash 4 worktrees')).toBeNull();
  await waitFor(() => expect(mocks.fetchTree.mock.calls.length).toBe(before + 1));
  expect(screen.queryByRole('alert')).toBeNull();
  confirm.mockRestore();
});

test('dirty and dev-app targets are skipped, named, and never force-discarded', async () => {
  mocks.trashWorktree.mockImplementation((_project: string, name: string) => {
    if (name === 'abuja' || name === 'asuncion') return Promise.reject(conflict('dirty_worktree'));
    if (name === 'post-g3') return Promise.reject(conflict('dev_app_running'));
    return Promise.resolve(undefined);
  });
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  fireEvent.click(screen.getByLabelText('Trash 4 worktrees'));

  const strip = await screen.findByRole('alert');
  expect(strip.textContent).toContain('Trashed 1.');
  expect(strip.textContent).toContain(
    'Skipped 2 with uncommitted changes: depot/abuja, depot/asuncion.',
  );
  expect(strip.textContent).toContain('Skipped 1 with a running dev app: depot/post-g3.');
  // Every call is the plain one — the retry that single-worktree trash offers has no bulk twin.
  expect(mocks.trashWorktree).toHaveBeenCalledTimes(4);
  expect(mocks.trashWorktree.mock.calls.every((call) => call.length === 2)).toBe(true);
  confirm.mockRestore();
});

test('a worktree with a live session is skipped before the route is called', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  const withAgent = treeOf(
    worktree({ name: 'abuja', touched_at: OLD }),
    worktree({
      name: 'abu-dhabi',
      touched_at: OLD,
      sessions: [session({ id: 'live-1', worktree: 'abu-dhabi' })],
    }),
  );
  mocks.fetchTree.mockResolvedValue(withAgent);
  render(<App />);
  await screen.findByLabelText('Select worktree abu-dhabi');
  fireEvent.click(screen.getByLabelText('Select worktrees'));

  // A live session keeps it out of the stale group, so tick it by hand.
  fireEvent.click(screen.getByLabelText('Select abu-dhabi'));
  fireEvent.click(screen.getByLabelText('Select abuja'));
  fireEvent.click(screen.getByLabelText('Trash 2 worktrees'));

  const strip = await screen.findByRole('alert');
  expect(strip.textContent).toContain('Skipped 1 with a live session: depot/abu-dhabi.');
  expect(mocks.trashWorktree.mock.calls).toEqual([['depot', 'abuja']]);
  confirm.mockRestore();
});

test('an unexpected failure stops the loop and reports what was not attempted', async () => {
  mocks.trashWorktree.mockImplementation((_project: string, name: string) =>
    name === 'asuncion'
      ? Promise.reject(new Error('archive_cmd failed'))
      : Promise.resolve(undefined),
  );
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  fireEvent.click(screen.getByLabelText('Trash 4 worktrees'));

  const strip = await screen.findByRole('alert');
  expect(strip.textContent).toContain('Trashed 1.');
  expect(strip.textContent).toContain('Stopped at depot/asuncion:');
  expect(strip.textContent).toContain('archive_cmd failed');
  expect(strip.textContent).toContain('2 not attempted.');
  // lisbon and post-g3 were never touched.
  expect(mocks.trashWorktree.mock.calls).toEqual([
    ['depot', 'abuja'],
    ['depot', 'asuncion'],
  ]);
  confirm.mockRestore();
});

test('cancelling the confirm calls nothing and leaves select mode as it was', async () => {
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  fireEvent.click(screen.getByLabelText('Trash 4 worktrees'));

  expect(mocks.trashWorktree).not.toHaveBeenCalled();
  expect(screen.getByText('4 selected')).toBeTruthy();
  confirm.mockRestore();
});

test('the confirm names every target, however many one click ticked', async () => {
  // `Select all stale` is one click that can tick twenty. Nothing may be force-removed without
  // appearing in the only dialog before the removal, so there is no cap and no "+K more".
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
  const names = Array.from({ length: 20 }, (_, index) => `w${String(index).padStart(2, '0')}`);
  const many = treeOf(main, ...names.map((name) => worktree({ name, touched_at: OLD })));
  await enterSelectMode(many);
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  fireEvent.click(screen.getByLabelText('Trash 20 worktrees'));

  const [message] = confirm.mock.calls[0] as [string];
  expect(message).toBe(
    `Trash 20 worktrees? This removes their Git checkouts.\n${names
      .map((name) => `depot/${name}`)
      .join(', ')}`,
  );
  for (const name of names) expect(message).toContain(name);
  expect(message).not.toContain('more');
  confirm.mockRestore();
});

test('trashing the selected worktree in bulk clears the selection', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select worktree abuja'));
  await waitFor(() =>
    expect(window.localStorage.getItem('depot.selected.v1')).toBe(
      JSON.stringify({ project: 'depot', worktree: 'abuja' }),
    ),
  );

  fireEvent.click(screen.getByLabelText('Select abuja'));
  fireEvent.click(screen.getByLabelText('Trash 1 worktrees'));

  await waitFor(() => expect(window.localStorage.getItem('depot.selected.v1')).toBe('null'));
  confirm.mockRestore();
});

test('leaving select mode clears the checked set', async () => {
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  expect(screen.getByText('4 selected')).toBeTruthy();

  fireEvent.click(screen.getByText('Cancel'));
  fireEvent.click(screen.getByLabelText('Select worktrees'));
  expect(screen.getByText('0 selected')).toBeTruthy();
});

// ── active-work stage ──────────────────────────────────────────────────────────────────────

test('a live session on the stage opens its pane and selects its worktree', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Open codex · main'));

  expect(stageTitles()).toEqual(['codex · main']);
  // 01's rule: opening a session selects the worktree it belongs to.
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
});

test('a recent worktree on the stage selects it', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Go to side in depot'));

  expect(screen.getByLabelText('depot / side')).toBeTruthy();
  expect(screen.getByText('Launch a session')).toBeTruthy();
});

test('the stage skips stale and missing worktrees, and orders the rest by recency', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({ name: 'older', touched_at: new Date(Date.now() - 5 * 86_400_000).toISOString() }),
      worktree({ name: 'dead', touched_at: OLD }),
      worktree({ name: 'ghost', missing: true, path: null, branch: null, touched_at: null }),
      worktree({ name: 'newer' }),
    ),
  );
  render(<App />);
  await screen.findByLabelText('Go to newer in depot');

  const listed = [...document.querySelectorAll('.active-row')].map((row) =>
    row.getAttribute('aria-label'),
  );
  expect(listed).toEqual(['Go to newer in depot', 'Go to older in depot']);
});

test('with nothing live and nothing recent the stage says so', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(worktree({ name: 'dead', touched_at: OLD }), worktree({ name: 'gone', missing: true })),
  );
  render(<App />);

  expect(await screen.findByText('Select a worktree')).toBeTruthy();
});

test('selecting a worktree replaces the active-work stage with its launch buttons', async () => {
  await renderApp();
  expect(screen.getByLabelText('Open codex · main')).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Select worktree side'));

  expect(screen.queryByLabelText('Open codex · main')).toBeNull();
  expect(screen.getByText('Launch a session')).toBeTruthy();
});

test('a target that loses its checkout before the confirm is dropped, not abandoned', async () => {
  // Its checkbox unmounts with the row, so it cannot be unticked; if it stayed a target the
  // route would 404, and a 404 reads as an unexpected failure that abandons the whole batch.
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  await enterSelectMode();
  fireEvent.click(screen.getByLabelText('Select abuja'));
  fireEvent.click(screen.getByLabelText('Select lisbon'));
  expect(screen.getByText('2 selected')).toBeTruthy();

  // abuja is removed out of band — another device, or a stray `git worktree remove`.
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      main,
      worktree({ name: 'abuja', missing: true, path: null, branch: null, touched_at: null }),
      worktree({ name: 'lisbon', touched_at: OLD }),
    ),
  );
  await act(async () => {
    eventsMock.fireTreeChanged?.();
  });
  await waitFor(() => expect(screen.queryByLabelText('Select abuja')).toBeNull());

  fireEvent.click(screen.getByLabelText('Trash 2 worktrees'));

  await waitFor(() => expect(mocks.trashWorktree).toHaveBeenCalledTimes(1));
  expect(mocks.trashWorktree.mock.calls).toEqual([['depot', 'lisbon']]);
  expect(confirm).toHaveBeenCalledWith(
    'Trash 1 worktrees? This removes their Git checkouts.\ndepot/lisbon',
  );
  // The batch finished normally: nothing was reported as stopped or not attempted.
  expect(screen.queryByRole('alert')).toBeNull();
  confirm.mockRestore();
});

test('a batch spanning two projects tells same-named worktrees apart', async () => {
  // `remove-conductor-scripts` exists in two projects on the real registry, both stale. A bare
  // name in a destroy-or-not dialog would render that string twice and say nothing about which
  // checkout is about to go.
  mocks.trashWorktree.mockImplementation((project: string) =>
    project === 'melting-v1' ? Promise.reject(conflict('dirty_worktree')) : Promise.resolve(),
  );
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  const shared = () => worktree({ name: 'remove-conductor-scripts', touched_at: OLD });
  mocks.fetchTree.mockResolvedValue({
    projects: [
      { name: 'depot', repo: '/repo', dev: true, worktrees: [main, shared()] },
      { name: 'melting-v1', repo: '/two', dev: false, worktrees: [shared()] },
    ],
    unassigned_sessions: [],
    launchers: [],
  });
  render(<App />);
  await screen.findByLabelText('Select worktree main');
  fireEvent.click(screen.getByLabelText('Select worktrees'));
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  fireEvent.click(screen.getByLabelText('Select all stale in melting-v1'));

  fireEvent.click(screen.getByLabelText('Trash 2 worktrees'));

  expect(confirm).toHaveBeenCalledWith(
    'Trash 2 worktrees? This removes their Git checkouts.\n' +
      'depot/remove-conductor-scripts, melting-v1/remove-conductor-scripts',
  );
  const strip = await screen.findByRole('alert');
  expect(strip.textContent).toContain(
    'Skipped 1 with uncommitted changes: melting-v1/remove-conductor-scripts.',
  );
  expect(mocks.trashWorktree.mock.calls).toEqual([
    ['depot', 'remove-conductor-scripts'],
    ['melting-v1', 'remove-conductor-scripts'],
  ]);
  confirm.mockRestore();
});
