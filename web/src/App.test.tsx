// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { SessionNode, TrashConflict, Tree as TreeData } from './api.ts';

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
}));

vi.mock('./api.ts', () => mocks);
vi.mock('./useEvents.ts', () => ({
  useEvents: () => ({ status: eventsMock.status, reconnect: eventsMock.reconnect }),
}));
vi.mock('./components/TerminalPane.tsx', () => ({
  TerminalPane: ({
    session,
    title,
    onClose,
  }: {
    session: string;
    title: string;
    onClose: (id: string) => void;
  }) => (
    <div data-testid="terminal-pane">
      <span>{title}</span>
      <span>{session}</span>
      <button onClick={() => onClose(session)}>close pane</button>
    </div>
  ),
}));
vi.mock('./components/DiffPane.tsx', () => ({
  DiffPane: ({ title }: { title: string }) => <div data-testid="diff-pane">{title}</div>,
}));
vi.mock('./components/MarkdownPane.tsx', () => ({
  MarkdownPane: ({ title }: { title: string }) => <div data-testid="markdown-pane">{title}</div>,
}));

import { App } from './App.tsx';

const session: SessionNode = {
  id: 'session-1',
  project: 'depot',
  worktree: 'main',
  tmux_session: 'session-main',
  launcher: 'codex',
  provider: 'codex',
  kind: 'agent',
  created_at: '2026-08-03T10:00:00Z',
  closed_at: null,
  last_seen_at: '2026-08-03T10:00:00Z',
  live: true,
  state: 'live',
};

const tree: TreeData = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      dev: true,
      worktrees: [
        {
          name: 'main',
          path: '/worktrees/main',
          branch: 'main',
          dirty: true,
          ahead: 1,
          behind: 0,
          missing: false,
          sessions: [session],
          dev_app: null,
        },
      ],
    },
  ],
  unassigned_sessions: [],
  launchers: [
    { name: 'codex', launch: 'codex', provider: 'codex', kind: 'agent' },
    { name: 'shell', launch: 'bash', provider: null, kind: 'terminal' },
  ],
};

const newSession: SessionNode = {
  ...session,
  id: 'session-2',
  tmux_session: 'session-new',
  launcher: 'shell',
  provider: null,
  kind: 'terminal',
};

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  eventsMock.status = 'online';
  mocks.fetchTree.mockResolvedValue(tree);
  mocks.addProject.mockResolvedValue({ name: 'payments' });
  mocks.launchSession.mockResolvedValue(newSession);
  mocks.closeSession.mockResolvedValue(undefined);
  mocks.createWorktree.mockResolvedValue({});
  mocks.trashWorktree.mockResolvedValue(undefined);
  mocks.startDevApp.mockResolvedValue({ session: 'dev-depot--main', state: 'live', port: 43123 });
  mocks.stopDevApp.mockResolvedValue(undefined);
  vi.spyOn(window, 'confirm').mockReturnValue(true);
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  window.history.replaceState({}, '', '/');
});

function conflictError(detail: TrashConflict): Error {
  return Object.assign(new Error(`conflict: ${detail.code}`), { detail });
}

test('opens an ordinary worktree as an operational control room', async () => {
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByRole('button', { name: 'Open worktree main' }));

  expect(await screen.findByRole('heading', { name: 'main' })).toBeTruthy();
  expect(screen.getByText('Dirty Git worktree')).toBeTruthy();
  expect(
    screen.queryByText(/initialize|checkpoint|objective|memory readiness|archive/i),
  ).toBeNull();
});

test('opens an existing session without launching anything', async () => {
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByText('session-main'));

  expect(await screen.findByTestId('terminal-pane')).toBeTruthy();
  expect(mocks.launchSession).not.toHaveBeenCalled();
});

test('launches an opaque preset without a prompt field', async () => {
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByTitle('launch in main'));
  fireEvent.change(screen.getByLabelText('launcher'), { target: { value: 'shell' } });
  fireEvent.click(screen.getByText('launch'));

  expect(mocks.launchSession).toHaveBeenCalledWith('depot', 'main', 'shell');
  expect(screen.queryByLabelText('prompt')).toBeNull();
  await waitFor(() => expect(screen.getByText('session-new')).toBeTruthy());
});

test('close, create, diff, file, dev, and trash controls use operational callbacks', async () => {
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByTitle('close session-main'));
  expect(mocks.closeSession).toHaveBeenCalledWith('session-1');

  fireEvent.click(screen.getByTitle('new worktree in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/x' } });
  fireEvent.click(screen.getByText('create worktree'));
  expect(mocks.createWorktree).toHaveBeenCalledWith('depot', 'feat/x');

  fireEvent.click(screen.getByTitle('diff for main'));
  fireEvent.click(screen.getByTitle('files in main'));
  expect(screen.getByTestId('diff-pane')).toBeTruthy();
  expect(screen.getByTestId('markdown-pane')).toBeTruthy();

  fireEvent.click(screen.getByTitle('start dev app in main'));
  await waitFor(() => expect(mocks.startDevApp).toHaveBeenCalledWith('depot', 'main'));

  fireEvent.click(screen.getByTitle('trash main'));
  expect(mocks.trashWorktree).toHaveBeenCalledWith('depot', 'main');
});

test('a dirty-worktree trash conflict offers a confirmed allow-dirty retry', async () => {
  mocks.trashWorktree.mockRejectedValueOnce(
    conflictError({ code: 'dirty_worktree', dirty: true, message: 'worktree is dirty' }),
  );
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByTitle('trash main'));

  await waitFor(() => expect(mocks.trashWorktree).toHaveBeenCalledTimes(2));
  expect(mocks.trashWorktree).toHaveBeenLastCalledWith('depot', 'main', true);
});

test('declining the allow-dirty confirm leaves the worktree alone', async () => {
  mocks.trashWorktree.mockRejectedValueOnce(
    conflictError({ code: 'dirty_worktree', dirty: true, message: 'worktree is dirty' }),
  );
  const confirm = vi.spyOn(window, 'confirm').mockReturnValueOnce(true).mockReturnValueOnce(false);
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByTitle('trash main'));

  await waitFor(() => expect(confirm).toHaveBeenCalledTimes(2));
  expect(mocks.trashWorktree).toHaveBeenCalledTimes(1);
});

test('a running dev app blocks trash with a readable message', async () => {
  mocks.trashWorktree.mockRejectedValueOnce(
    conflictError({ code: 'dev_app_running', session: 'dev-depot--main' }),
  );
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByTitle('trash main'));

  expect(await screen.findByText(/dev app is still running/)).toBeTruthy();
  expect(mocks.trashWorktree).toHaveBeenCalledTimes(1);
});

test('a /session/<id> deep link opens its terminal once the tree resolves', async () => {
  window.history.replaceState({}, '', '/session/session-1');
  render(<App />);

  const pane = await screen.findByTestId('terminal-pane');
  expect(within(pane).getByText('session-main')).toBeTruthy();
  expect(window.location.pathname).toBe('/');
  expect(mocks.launchSession).not.toHaveBeenCalled();
});

test('a deep link evicts the oldest restored pane when the layout is full', async () => {
  const other: SessionNode = { ...session, id: 'session-9', tmux_session: 'session-nine' };
  mocks.fetchTree.mockResolvedValue({
    ...tree,
    projects: [
      {
        ...tree.projects[0]!,
        worktrees: [{ ...tree.projects[0]!.worktrees[0]!, sessions: [session, other] }],
      },
    ],
  });
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      { kind: 'terminal', id: 'session-nine', title: 'nine', session: 'session-nine' },
      { kind: 'diff', id: 'diff:depot/main', title: 'd', project: 'depot', worktree: 'main' },
      { kind: 'markdown', id: 'file:depot/main', title: 'f', project: 'depot', worktree: 'main' },
    ]),
  );
  window.history.replaceState({}, '', '/session/session-1');
  render(<App />);

  await screen.findByTestId('diff-pane');
  await waitFor(() => {
    const panes = screen.getAllByTestId('terminal-pane');
    expect(panes).toHaveLength(1);
    expect(within(panes[0]!).getByText('session-main')).toBeTruthy();
  });
  expect(screen.getByTestId('markdown-pane')).toBeTruthy();
});

test('exhausted event retries surface an offline banner whose reconnect refetches', async () => {
  eventsMock.status = 'offline';
  render(<App />);
  await screen.findByText('session-main');

  expect(screen.getByText(/tree may be stale/)).toBeTruthy();
  const fetches = mocks.fetchTree.mock.calls.length;
  fireEvent.click(screen.getByRole('button', { name: 'Reconnect' }));

  expect(eventsMock.reconnect).toHaveBeenCalled();
  expect(mocks.fetchTree.mock.calls.length).toBeGreaterThan(fetches);
});

test('the sidebar refresh control refetches the tree on demand', async () => {
  render(<App />);
  await screen.findByText('session-main');

  const fetches = mocks.fetchTree.mock.calls.length;
  fireEvent.click(screen.getByRole('button', { name: 'Refresh tree' }));

  expect(mocks.fetchTree.mock.calls.length).toBeGreaterThan(fetches);
});

// `setup_cmd` is what carries the harness into a new worktree and is the only hook that runs
// before a checkout is usable, so a project registered here without one is silently half-built.
test('project registration sends both the setup command and the dev command', async () => {
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByRole('button', { name: 'Add project' }));
  fireEvent.change(screen.getByLabelText('project name'), { target: { value: 'payments' } });
  fireEvent.change(screen.getByLabelText('local repository'), {
    target: { value: '/repo/payments' },
  });
  fireEvent.change(screen.getByLabelText('setup command'), { target: { value: 'make setup' } });
  fireEvent.change(screen.getByLabelText('dev command'), { target: { value: 'npm run dev' } });
  fireEvent.click(screen.getByRole('button', { name: 'Add local project' }));

  expect(mocks.addProject).toHaveBeenCalledWith({
    name: 'payments',
    source: { kind: 'local', path: '/repo/payments' },
    setup_cmd: 'make setup',
    dev_cmd: 'npm run dev',
    single_instance: true,
  });
});

test('project registration omits the setup command when it is left blank', async () => {
  render(<App />);
  await screen.findByText('session-main');

  fireEvent.click(screen.getByRole('button', { name: 'Add project' }));
  fireEvent.change(screen.getByLabelText('project name'), { target: { value: 'payments' } });
  fireEvent.change(screen.getByLabelText('local repository'), {
    target: { value: '/repo/payments' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Add local project' }));

  expect(mocks.addProject).toHaveBeenCalledWith({
    name: 'payments',
    source: { kind: 'local', path: '/repo/payments' },
    single_instance: true,
  });
});
