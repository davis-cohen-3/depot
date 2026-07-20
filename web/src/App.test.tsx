// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { ChatNode, Tree as TreeData } from './api.ts';
import { reportDepotUpdateReady, resetDepotUpdateReady } from './pwa.ts';

const launchChat = vi.fn();
const closeChat = vi.fn();
const fetchTree = vi.fn();
const archiveWorkspace = vi.fn();
const unarchiveWorkspace = vi.fn();
const trashWorkspace = vi.fn();
const createWorkspace = vi.fn();
const addProject = vi.fn();
const createPr = vi.fn();
const fetchPrStatus = vi.fn();
const startDevServer = vi.fn();
const stopDevServer = vi.fn();
const fetchDiff = vi.fn();
const fetchFile = vi.fn();
const fetchWorkspaceMemory = vi.fn();
const fetchWorkspaceSetup = vi.fn();
const createWorkspaceCheckpoint = vi.fn();
const retryWorkspaceSetup = vi.fn();
const initializeWorkspaceMemory = vi.fn();

vi.mock('./api.ts', () => ({
  fetchTree: () => fetchTree(),
  launchChat: (...args: unknown[]) => launchChat(...args),
  closeChat: (...args: unknown[]) => closeChat(...args),
  archiveWorkspace: (...args: unknown[]) => archiveWorkspace(...args),
  unarchiveWorkspace: (...args: unknown[]) => unarchiveWorkspace(...args),
  trashWorkspace: (...args: unknown[]) => trashWorkspace(...args),
  createWorkspace: (...args: unknown[]) => createWorkspace(...args),
  addProject: (...args: unknown[]) => addProject(...args),
  createPr: (...args: unknown[]) => createPr(...args),
  fetchPrStatus: (...args: unknown[]) => fetchPrStatus(...args),
  startDevServer: (...args: unknown[]) => startDevServer(...args),
  stopDevServer: (...args: unknown[]) => stopDevServer(...args),
  fetchDiff: (...args: unknown[]) => fetchDiff(...args),
  fetchFile: (...args: unknown[]) => fetchFile(...args),
  fetchWorkspaceMemory: (...args: unknown[]) => fetchWorkspaceMemory(...args),
  fetchWorkspaceSetup: (...args: unknown[]) => fetchWorkspaceSetup(...args),
  createWorkspaceCheckpoint: (...args: unknown[]) => createWorkspaceCheckpoint(...args),
  retryWorkspaceSetup: (...args: unknown[]) => retryWorkspaceSetup(...args),
  initializeWorkspaceMemory: (...args: unknown[]) => initializeWorkspaceMemory(...args),
}));
vi.mock('./useEvents.ts', () => ({ useEvents: () => {} }));
vi.mock('./components/TerminalPane.tsx', () => ({
  TerminalPane: ({ session }: { session: string }) => <div data-testid="pane">{session}</div>,
}));

import { App } from './App.tsx';

const chat: ChatNode = {
  id: 'uuid-1',
  project: 'depot',
  workspace: 'main',
  profile: 'claude',
  tmux_session: 'chat-1a2b3c4d',
  created_at: 'x',
  closed_at: null,
  live: true,
  state: 'unknown',
};

const tree: TreeData = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      dev: true,
      workspaces: [
        {
          name: 'main',
          path: '/ws/main',
          branch: 'feat/thing',
          dirty: false,
          ahead: 0,
          behind: 0,
          missing: false,
          archived: false,
          workspace_id: 'workspace-1',
          memory_initialized: true,
          chats: [chat],
          dev_server: null,
        },
      ],
    },
  ],
  unassigned: [],
  profiles: ['claude'],
  terminal_profiles: ['shell'],
};

beforeEach(() => {
  vi.clearAllMocks();
  window.localStorage.clear();
  window.history.replaceState({}, '', '/');
  fetchTree.mockResolvedValue(tree);
  fetchPrStatus.mockResolvedValue('—'); // lazy on-load fetch: no PR by default
  createWorkspace.mockResolvedValue(undefined);
  addProject.mockResolvedValue(undefined);
  fetchWorkspaceMemory.mockResolvedValue({
    map: {
      workspace_id: 'workspace-1',
      updated_at: '2026-07-20T10:00:00Z',
      title: 'Depot delivery',
      objective: 'Ready to dogfood Depot.',
      state: 'active',
      current_position: 'Backend vertical slice is running.',
      next_milestone: 'Wire the cockpit.',
      blockers: [],
      active_documents: ['specs/workspace-memory-v1/plan.md'],
      recent_records: [],
      handoff: null,
    },
    validation: { valid: true, issues: [] },
    history: [],
  });
  fetchWorkspaceSetup.mockResolvedValue({
    configured: true,
    run: { status: 'succeeded', command: 'make setup', exit_code: 0 },
    log: 'setup complete\n',
    truncated: false,
  });
  createWorkspaceCheckpoint.mockResolvedValue({
    record_id: 'checkpoint-1',
    path: 'history/checkpoint-1.md',
    updated_at: '2026-07-20T10:05:00Z',
  });
  retryWorkspaceSetup.mockResolvedValue(undefined);
  initializeWorkspaceMemory.mockResolvedValue({ workspace_id: 'workspace-1' });
});
afterEach(() => {
  cleanup();
  resetDepotUpdateReady();
  vi.unstubAllGlobals();
});

test('the default view is an operational dashboard backed by the tree projection', async () => {
  render(<App />);

  expect(await screen.findByRole('heading', { name: 'Projects & workspaces' })).toBeTruthy();
  expect(screen.getByText('1 project · 1 workspace · 1 live chat')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'View depot/main workspace' })).toBeTruthy();
  expect(screen.getByText('memory ready')).toBeTruthy();
});

test('an available application build asks before reloading active terminal clients', async () => {
  render(<App />);
  await screen.findByRole('heading', { name: 'Projects & workspaces' });

  reportDepotUpdateReady();

  expect((await screen.findByRole('status')).textContent).toContain(
    'A newer Depot build is ready.',
  );
  expect(screen.getByRole('button', { name: 'Reload Depot' })).toBeTruthy();
});

test('a dashboard workspace row opens the authoritative workspace projection', async () => {
  render(<App />);

  fireEvent.click(await screen.findByRole('button', { name: 'View depot/main workspace' }));

  expect(fetchWorkspaceMemory).toHaveBeenCalledWith('depot', 'main');
  expect(fetchWorkspaceSetup).toHaveBeenCalledWith('depot', 'main');
  expect(await screen.findByText('Ready to dogfood Depot.')).toBeTruthy();
});

test('phone navigation moves from dashboard to workspace and back one level', async () => {
  const { container } = render(<App />);
  const shell = () => container.querySelector('.shell');

  fireEvent.click(await screen.findByRole('button', { name: 'View depot/main workspace' }));
  await screen.findByText('Ready to dogfood Depot.');
  expect(shell()?.getAttribute('data-mobile-view')).toBe('workspace');

  fireEvent.click(screen.getByTitle('back to dashboard'));
  expect(shell()?.getAttribute('data-mobile-view')).toBe('tree');
  expect(screen.getByRole('heading', { name: 'Projects & workspaces' })).toBeTruthy();
});

test('a /chat/<id> deep link opens that chat pane on load and cleans the url', async () => {
  window.history.pushState({}, '', '/chat/uuid-1');
  render(<App />);

  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('chat-1a2b3c4d'));
  expect(window.location.pathname).toBe('/');
});

test('restoring a layout reattaches only live sessions without launching an agent', async () => {
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      {
        kind: 'terminal',
        id: 'chat-1a2b3c4d',
        title: 'claude · chat-1a2b3c4d',
        session: 'chat-1a2b3c4d',
      },
      {
        kind: 'terminal',
        id: 'chat-stale',
        title: 'codex · chat-stale',
        session: 'chat-stale',
      },
    ]),
  );

  render(<App />);

  const showRestoredPane = await screen.findByRole('button', { name: 'Show 1 open pane' });
  expect(screen.queryByTestId('pane')).toBeNull();
  fireEvent.click(showRestoredPane);
  expect((await screen.findByTestId('pane')).textContent).toBe('chat-1a2b3c4d');
  expect(screen.queryByText('chat-stale')).toBeNull();
  expect(launchChat).not.toHaveBeenCalled();
});

test('a restored layout opens on the dashboard with panes available explicitly', async () => {
  window.localStorage.setItem(
    'depot.panes.v1',
    JSON.stringify([
      {
        kind: 'terminal',
        id: 'chat-1a2b3c4d',
        title: 'claude · chat-1a2b3c4d',
        session: 'chat-1a2b3c4d',
      },
    ]),
  );

  render(<App />);

  await waitFor(() => expect(screen.getByTitle('show panes')).toBeTruthy());
  expect(screen.getByRole('heading', { name: 'Projects & workspaces' })).toBeTruthy();
  expect(screen.queryByTestId('pane')).toBeNull();
  expect(launchChat).not.toHaveBeenCalled();
});

test('a deep link to an unknown chat id opens nothing and does not crash', async () => {
  window.history.pushState({}, '', '/chat/does-not-exist');
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  expect(screen.queryByTestId('pane')).toBeNull();
  expect(window.location.pathname).toBe('/');
});

test('opening a chat switches the mobile view to panes; back returns to tree', async () => {
  const { container } = render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  const shell = () => container.querySelector('.shell');
  expect(shell()?.getAttribute('data-mobile-view')).toBe('tree');

  fireEvent.click(screen.getByText('chat-1a2b3c4d'));
  await waitFor(() => expect(shell()?.getAttribute('data-mobile-view')).toBe('panes'));

  fireEvent.click(screen.getByTitle('back to tree'));
  expect(shell()?.getAttribute('data-mobile-view')).toBe('tree');
});

test('toggling a chat closed from the tree stays on the tree, not an empty panes view', async () => {
  const { container } = render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  const shell = () => container.querySelector('.shell');
  // the tree row, not the (identically-labelled) pane that appears once open
  const treeRow = () => container.querySelector('.chat-row') as HTMLElement;

  fireEvent.click(treeRow()); // open -> panes
  await waitFor(() => expect(shell()?.getAttribute('data-mobile-view')).toBe('panes'));
  fireEvent.click(screen.getByTitle('back to tree')); // -> tree, pane still open

  fireEvent.click(treeRow()); // tap again closes it — must NOT jump to panes
  await waitFor(() => expect(screen.queryByTestId('pane')).toBeNull());
  expect(shell()?.getAttribute('data-mobile-view')).toBe('tree');
});

test('the "show panes" button jumps back to an open pane from the tree', async () => {
  const { container } = render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  const shell = () => container.querySelector('.shell');

  fireEvent.click(screen.getByText('chat-1a2b3c4d')); // open -> panes
  fireEvent.click(screen.getByTitle('back to tree')); // -> tree, pane still open
  expect(screen.queryByTestId('pane')).toBeNull();

  fireEvent.click(screen.getByTitle('show panes'));
  expect(shell()?.getAttribute('data-mobile-view')).toBe('panes');
  expect(screen.getByTestId('pane')).toBeTruthy();
});

test('launching opens a pane for the returned session', async () => {
  launchChat.mockResolvedValue({ ...chat, id: 'uuid-2', tmux_session: 'chat-new' });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('new chat in main'));
  fireEvent.change(screen.getByLabelText('prompt'), { target: { value: 'go' } });
  fireEvent.click(screen.getByText('launch'));

  expect(launchChat).toHaveBeenCalledWith('depot', 'main', 'claude', 'go');
  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('chat-new'));
});

test('confirmed close calls closeChat and closes the open pane', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  closeChat.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByText('chat-1a2b3c4d'));
  expect(screen.getByTestId('pane').textContent).toBe('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('close chat-1a2b3c4d'));

  expect(closeChat).toHaveBeenCalledWith('uuid-1');
  await waitFor(() => expect(screen.queryByTestId('pane')).toBeNull());
});

test('cancelled close does not call closeChat', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(false);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('close chat-1a2b3c4d'));

  expect(closeChat).not.toHaveBeenCalled();
});

test('archive calls archiveWorkspace', async () => {
  archiveWorkspace.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('archive main'));

  expect(archiveWorkspace).toHaveBeenCalledWith('depot', 'main');
});

test('confirmed trash calls trashWorkspace and closes the workspace pane', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  trashWorkspace.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByText('chat-1a2b3c4d'));
  expect(screen.getByTestId('pane').textContent).toBe('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('trash main'));

  expect(trashWorkspace).toHaveBeenCalledWith('depot', 'main');
  await waitFor(() => expect(screen.queryByTestId('pane')).toBeNull());
});

test('cancelled trash does not call trashWorkspace', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(false);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('trash main'));

  expect(trashWorkspace).not.toHaveBeenCalled();
});

test('creating a workspace calls createWorkspace', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('new workspace in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/x' } });
  fireEvent.change(screen.getByLabelText('workspace title'), {
    target: { value: 'Build project onboarding' },
  });
  fireEvent.change(screen.getByLabelText('objective'), {
    target: { value: 'Add local and GitHub projects.' },
  });
  fireEvent.click(screen.getByText('create'));

  expect(createWorkspace).toHaveBeenCalledWith(
    'depot',
    'feat/x',
    'Build project onboarding',
    'Add local and GitHub projects.',
  );
});

test('adding a local project registers it and refreshes the tree', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByRole('button', { name: 'Add project' }));
  fireEvent.change(screen.getByLabelText('project name'), { target: { value: 'payments' } });
  fireEvent.change(screen.getByLabelText('local repository'), {
    target: { value: '/Users/davis/code/payments' },
  });
  fireEvent.change(screen.getByLabelText('worktree root'), {
    target: { value: '/Users/davis/workspaces/payments' },
  });
  fireEvent.change(screen.getByLabelText('setup command'), {
    target: { value: 'make setup' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Add local project' }));

  expect(addProject).toHaveBeenCalledWith({
    name: 'payments',
    source: { kind: 'local', path: '/Users/davis/code/payments' },
    worktree_root: '/Users/davis/workspaces/payments',
    setup_cmd: 'make setup',
    single_instance: true,
  });
  await waitFor(() => expect(fetchTree).toHaveBeenCalledTimes(2));
});

test('adding a GitHub project clones into an explicit destination', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByRole('button', { name: 'Add project' }));
  fireEvent.click(screen.getByRole('button', { name: 'Clone from GitHub' }));
  fireEvent.change(screen.getByLabelText('project name'), { target: { value: 'warehouse' } });
  fireEvent.change(screen.getByLabelText('GitHub repository'), {
    target: { value: 'davis-cohen-3/warehouse' },
  });
  fireEvent.change(screen.getByLabelText('clone destination'), {
    target: { value: '/Users/davis/code/warehouse' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Clone and add project' }));

  expect(addProject).toHaveBeenCalledWith({
    name: 'warehouse',
    source: {
      kind: 'github',
      repository: 'davis-cohen-3/warehouse',
      destination: '/Users/davis/code/warehouse',
    },
    single_instance: true,
  });
});

test('opening a workspace loads its memory and authoritative setup state', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));

  expect(fetchWorkspaceMemory).toHaveBeenCalledWith('depot', 'main');
  expect(fetchWorkspaceSetup).toHaveBeenCalledWith('depot', 'main');
  expect(await screen.findByText('Ready to dogfood Depot.')).toBeTruthy();
  expect(screen.getByText('setup succeeded')).toBeTruthy();
});

test('an existing chat can be opened from the workspace without launching a provider', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));

  fireEvent.click(await screen.findByRole('button', { name: 'Open claude chat chat-1a2b3c4d' }));

  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('chat-1a2b3c4d'));
  expect(launchChat).not.toHaveBeenCalled();
});

test('a new provider chat starts only after explicit submission from the workspace', async () => {
  launchChat.mockResolvedValue({ ...chat, id: 'uuid-2', tmux_session: 'chat-new' });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));

  fireEvent.click(await screen.findByRole('button', { name: 'Start new chat in main' }));
  expect(launchChat).not.toHaveBeenCalled();
  fireEvent.change(screen.getByLabelText('prompt'), { target: { value: 'continue the work' } });
  fireEvent.click(screen.getByRole('button', { name: 'launch' }));

  expect(launchChat).toHaveBeenCalledWith('depot', 'main', 'claude', 'continue the work');
  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('chat-new'));
});

test('open panes survive navigation between the workspace and dashboard surfaces', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));
  fireEvent.click(await screen.findByRole('button', { name: 'Open claude chat chat-1a2b3c4d' }));
  await screen.findByTestId('pane');

  fireEvent.click(screen.getByRole('button', { name: 'Show workspace main' }));
  expect(await screen.findByText('Ready to dogfood Depot.')).toBeTruthy();
  expect(screen.queryByTestId('pane')).toBeNull();

  fireEvent.click(screen.getByRole('button', { name: 'Show dashboard' }));
  expect(screen.getByRole('heading', { name: 'Projects & workspaces' })).toBeTruthy();

  fireEvent.click(screen.getByRole('button', { name: 'Show 1 open pane' }));
  expect(await screen.findByTestId('pane')).toBeTruthy();
  expect(launchChat).not.toHaveBeenCalled();
});

test('writing a checkpoint uses the loaded memory version and reloads orientation', async () => {
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));
  await screen.findByText('Ready to dogfood Depot.');

  fireEvent.click(screen.getByRole('button', { name: 'Write checkpoint' }));
  fireEvent.change(screen.getByLabelText('progress'), {
    target: { value: 'The cockpit reads real memory.' },
  });
  fireEvent.change(screen.getByLabelText('current position'), {
    target: { value: 'Workspace overview is wired.' },
  });
  fireEvent.change(screen.getByLabelText('next milestone'), {
    target: { value: 'Finish pane composition.' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Save checkpoint' }));

  expect(createWorkspaceCheckpoint).toHaveBeenCalledWith('depot', 'main', {
    expected_updated_at: '2026-07-20T10:00:00Z',
    progress: 'The cockpit reads real memory.',
    current_position: 'Workspace overview is wired.',
    next_milestone: 'Finish pane composition.',
  });
  await waitFor(() => expect(fetchWorkspaceMemory).toHaveBeenCalledTimes(2));
});

test('failed setup can be retried and reloads its persisted state', async () => {
  fetchWorkspaceSetup.mockResolvedValueOnce({
    configured: true,
    run: { status: 'failed', command: 'make setup', exit_code: 2 },
    log: 'setup failed\n',
    truncated: false,
  });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));
  await screen.findByText('setup failed', { selector: '.setup-status' });

  fireEvent.click(screen.getByRole('button', { name: 'Retry setup' }));

  expect(retryWorkspaceSetup).toHaveBeenCalledWith('depot', 'main');
  await waitFor(() => expect(fetchWorkspaceSetup).toHaveBeenCalledTimes(2));
});

test('an existing worktree without memory can be initialized explicitly', async () => {
  fetchTree.mockResolvedValue({
    ...tree,
    projects: [
      {
        ...tree.projects[0]!,
        workspaces: [{ ...tree.projects[0]!.workspaces[0]!, memory_initialized: false }],
      },
    ],
  });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByRole('button', { name: 'Open workspace main' }));
  fireEvent.change(await screen.findByLabelText('workspace memory title'), {
    target: { value: 'Investigate checkout' },
  });
  fireEvent.change(screen.getByLabelText('workspace objective'), {
    target: { value: 'Find the duplicate charge race.' },
  });
  fireEvent.click(screen.getByRole('button', { name: 'Initialize workspace memory' }));

  expect(initializeWorkspaceMemory).toHaveBeenCalledWith(
    'depot',
    'main',
    'Investigate checkout',
    'Find the duplicate charge race.',
  );
  await waitFor(() => expect(fetchWorkspaceMemory).toHaveBeenCalledTimes(1));
});

test('starting a dev server opens its pane', async () => {
  startDevServer.mockResolvedValue({ session: 'dev-depot--main', state: 'running', port: 43123 });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('run dev server in main'));

  expect(startDevServer).toHaveBeenCalledWith('depot', 'main');
  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('dev-depot--main'));
});

test('a single_instance conflict prompts stop-and-start', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  const conflict = Object.assign(new Error('conflict'), {
    detail: { reason: 'single_instance', running_workspace: 'other' },
  });
  startDevServer
    .mockRejectedValueOnce(conflict)
    .mockResolvedValueOnce({ session: 'dev-depot--main', state: 'running', port: 43123 });
  stopDevServer.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('run dev server in main'));

  await waitFor(() => expect(stopDevServer).toHaveBeenCalledWith('depot', 'other'));
  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('dev-depot--main'));
});

test('the single_instance stop-and-start closes the superseded pane', async () => {
  vi.spyOn(window, 'confirm').mockReturnValue(true);
  const workspace = (
    name: string,
    dev: TreeData['projects'][0]['workspaces'][0]['dev_server'],
  ) => ({
    name,
    path: `/ws/${name}`,
    branch: 'b',
    dirty: false,
    ahead: 0,
    behind: 0,
    missing: false,
    archived: false,
    chats: [],
    dev_server: dev,
  });
  const twoWs: TreeData = {
    projects: [
      {
        name: 'depot',
        repo: '/repo',
        dev: true,
        workspaces: [
          workspace('main', null),
          workspace('other', { session: 'dev-depot--other', state: 'running', port: 43001 }),
        ],
      },
    ],
    unassigned: [],
    profiles: ['claude'],
    terminal_profiles: ['shell'],
  };
  fetchTree.mockResolvedValue(twoWs);
  const conflict = Object.assign(new Error('conflict'), {
    detail: { reason: 'single_instance', running_workspace: 'other' },
  });
  startDevServer
    .mockRejectedValueOnce(conflict)
    .mockResolvedValueOnce({ session: 'dev-depot--main', state: 'running', port: 43002 });
  stopDevServer.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('dev :43001');

  fireEvent.click(screen.getByText('dev :43001')); // open the running (other) pane
  expect(screen.getByTestId('pane').textContent).toBe('dev-depot--other');

  fireEvent.click(screen.getByTitle('run dev server in main'));

  await waitFor(() => expect(stopDevServer).toHaveBeenCalledWith('depot', 'other'));
  // getByTestId throws if two panes remain — passing proves the superseded pane was closed.
  await waitFor(() => expect(screen.getByTestId('pane').textContent).toBe('dev-depot--main'));
});

test('starting an already-running dev server resyncs without an error', async () => {
  const conflict = Object.assign(new Error('conflict'), {
    detail: { reason: 'already_running', workspace: 'main' },
  });
  startDevServer.mockRejectedValue(conflict);
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  const before = fetchTree.mock.calls.length;

  fireEvent.click(screen.getByTitle('run dev server in main'));

  await waitFor(() => expect(fetchTree.mock.calls.length).toBeGreaterThan(before));
  expect(screen.queryByText(/Error/)).toBeNull();
});

test('stopping a dev server closes its pane', async () => {
  const withDev: TreeData = {
    projects: [
      {
        name: 'depot',
        repo: '/repo',
        dev: true,
        workspaces: [
          {
            name: 'main',
            path: '/ws/main',
            branch: 'feat/thing',
            dirty: false,
            ahead: 0,
            behind: 0,
            missing: false,
            archived: false,
            chats: [chat],
            dev_server: { session: 'dev-depot--main', state: 'running', port: 43123 },
          },
        ],
      },
    ],
    unassigned: [],
    profiles: ['claude'],
    terminal_profiles: ['shell'],
  };
  fetchTree.mockResolvedValue(withDev);
  stopDevServer.mockResolvedValue(undefined);
  render(<App />);
  await screen.findByText('dev :43123');

  fireEvent.click(screen.getByText('dev :43123'));
  expect(screen.getByTestId('pane').textContent).toBe('dev-depot--main');

  fireEvent.click(screen.getByTitle('stop dev server in main'));

  expect(stopDevServer).toHaveBeenCalledWith('depot', 'main');
  await waitFor(() => expect(screen.queryByTestId('pane')).toBeNull());
});

test('creating a PR shows the returned status badge', async () => {
  createPr.mockResolvedValue('https://gh/pull/7');
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');
  expect(screen.queryByText('#7 open')).toBeNull(); // lazy load found no PR

  fetchPrStatus.mockResolvedValue('#7 open'); // now a PR exists
  fireEvent.click(screen.getByTitle('pr for main'));
  fireEvent.change(screen.getByLabelText('title'), { target: { value: 'Ship it' } });
  fireEvent.click(screen.getByText('create PR'));

  expect(createPr).toHaveBeenCalledWith('depot', 'main', 'Ship it', '');
  await screen.findByText('#7 open');
});

test('the diff pane renders changed files alongside a terminal pane', async () => {
  fetchDiff.mockResolvedValue({
    files: [
      {
        path: 'notes.md',
        old_path: null,
        status: 'untracked',
        binary: false,
        additions: 1,
        deletions: 0,
        hunks: [
          {
            header: '@@ -0,0 +1,1 @@',
            lines: [{ kind: 'add', content: 'hello world', old_n: null, new_n: 1 }],
          },
        ],
      },
    ],
  });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByText('chat-1a2b3c4d')); // a terminal pane
  fireEvent.click(screen.getByTitle('diff for main'));

  await screen.findByText('notes.md');
  expect(fetchDiff).toHaveBeenCalledWith('depot', 'main');
  expect(screen.getByText('hello world')).toBeTruthy();
  // getByTestId throws on >1 match: the lone terminal pane proves the diff pane is a separate kind.
  expect(screen.getByTestId('pane').textContent).toBe('chat-1a2b3c4d');
});

test('the markdown pane renders fetched markdown for a typed path', async () => {
  fetchFile.mockResolvedValue({ path: 'specs/spec.md', kind: 'markdown', content: '# Hello Spec' });
  render(<App />);
  await screen.findByText('chat-1a2b3c4d');

  fireEvent.click(screen.getByTitle('markdown in main'));
  fireEvent.change(screen.getByLabelText('artifact path'), {
    target: { value: 'specs/spec.md' },
  });
  fireEvent.click(screen.getByText('open'));

  const heading = await screen.findByText('Hello Spec');
  expect(heading.tagName).toBe('H1');
  expect(fetchFile).toHaveBeenCalledWith('depot', 'main', 'specs/spec.md');
});
