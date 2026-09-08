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

test('the rail lists worktrees and their sessions; the empty stage waits for a selection', async () => {
  await renderApp();
  expect(screen.getByLabelText('Select worktree side')).toBeTruthy();
  expect(screen.getByLabelText('Open session codex in main')).toBeTruthy();
  expect(screen.getByText('Select a worktree')).toBeTruthy();
});

test('selecting a worktree shows its context bar and launcher buttons', async () => {
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  expect(screen.getByLabelText('depot / main')).toBeTruthy();
  expect(screen.getByText('Launch a session')).toBeTruthy();
  expect(screen.getByLabelText('Launch codex')).toBeTruthy();
  expect(screen.getByLabelText('Launch shell')).toBeTruthy();
});

test('launching sends only project, worktree and launcher, and opens the pane', async () => {
  mocks.launchSession.mockResolvedValue(session({ id: 'session-2', tmux_session: 'tmux-new' }));
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
  fireEvent.click(screen.getByLabelText('Launch codex'));

  await waitFor(() => expect(screen.getByTestId('terminal-pane')).toBeTruthy());
  expect(mocks.launchSession).toHaveBeenCalledWith('depot', 'main', 'codex');
  expect(screen.getByText('tmux-new')).toBeTruthy();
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

  for (const label of ['codex 1', 'codex 2', 'codex 3', 'codex 4']) {
    fireEvent.click(screen.getByLabelText(`Open session ${label} in main`));
  }
  const titles = screen.getAllByTestId('terminal-pane').map((pane) => pane.textContent);
  expect(titles).toHaveLength(3);
  expect(titles[0]).toContain('codex 2 · main');
  expect(titles[2]).toContain('codex 4 · main');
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
  fireEvent.click(screen.getByLabelText('New worktree in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/thing' } });
  fireEvent.change(screen.getByLabelText('base'), { target: { value: 'origin/dev' } });
  mocks.fetchTree.mockResolvedValue(created);
  fireEvent.click(screen.getByText('Create'));

  await waitFor(() => expect(screen.getByLabelText('depot / thing')).toBeTruthy());
  expect(mocks.createWorktree).toHaveBeenCalledWith('depot', 'feat/thing', 'origin/dev');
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
  expect(screen.getByText('Select a worktree')).toBeTruthy();
  confirm.mockRestore();
});

test('trash closes the worktree dev, diff and file panes too', async () => {
  mocks.trashWorktree.mockResolvedValue(undefined);
  const confirm = vi.spyOn(window, 'confirm').mockReturnValue(true);
  mocks.fetchTree.mockResolvedValue(devRunning());

  await renderApp();
  fireEvent.click(screen.getByLabelText('Open dev app in main'));
  fireEvent.click(screen.getByText('Diff'));
  fireEvent.click(screen.getByText('File'));
  expect(screen.getByTestId('terminal-pane')).toBeTruthy();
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

test('a missing worktree disables every action but New worktree', async () => {
  mocks.fetchTree.mockResolvedValue(
    treeOf(
      worktree({ name: 'main', missing: true, path: null, branch: null, dirty: null, ahead: null }),
    ),
  );
  await renderApp();
  fireEvent.click(screen.getByLabelText('Select worktree main'));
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
  expect(screen.getByText('Select a worktree')).toBeTruthy();
  expect(screen.queryByLabelText('depot / vanished')).toBeNull();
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
