// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import type { Tree as TreeData, WorkspaceNode } from './api.ts';
import { Tree } from './components/Tree.tsx';

afterEach(cleanup);

function ws(overrides: Partial<WorkspaceNode> & { name: string }): WorkspaceNode {
  return {
    path: '/ws',
    branch: 'feat/thing',
    dirty: false,
    ahead: 0,
    behind: 0,
    missing: false,
    archived: false,
    chats: [],
    dev_server: null,
    ...overrides,
  };
}

const fixture: TreeData = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      dev: true,
      workspaces: [
        ws({
          name: 'main',
          dirty: true,
          chats: [
            {
              id: 'uuid-1',
              project: 'depot',
              workspace: 'main',
              profile: 'claude',
              tmux_session: 'chat-1a2b3c4d',
              created_at: 'x',
              closed_at: null,
              live: true,
              state: 'unknown',
            },
          ],
        }),
        ws({
          name: 'gone',
          path: null,
          branch: null,
          dirty: null,
          ahead: null,
          behind: null,
          missing: true,
        }),
      ],
    },
  ],
  unassigned: [
    {
      id: 'uuid-stray',
      project: '',
      workspace: '',
      profile: '',
      tmux_session: 'chat-stray',
      created_at: 'x',
      closed_at: null,
      live: true,
      state: 'unknown',
    },
  ],
  profiles: ['claude', 'codex'],
  terminal_profiles: ['shell'],
};

const defaults = {
  onToggle: () => {},
  onLaunch: () => {},
  onCloseChat: () => {},
  onSelectWorkspace: () => {},
  onCreateWorkspace: () => {},
  onArchive: () => {},
  onUnarchive: () => {},
  onTrash: () => {},
  onCreatePr: () => {},
  onStartDev: () => {},
  onStopDev: () => {},
  onOpenDiff: () => {},
  onOpenMarkdown: () => {},
  prBadges: {},
  setupLogs: {},
};

test('renders projects, workspaces, chats, and unassigned bucket', () => {
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} />);

  expect(screen.getByText('depot')).toBeTruthy();
  expect(screen.getByText('main')).toBeTruthy();
  expect(screen.getByText('chat-1a2b3c4d')).toBeTruthy();
  expect(screen.getByText('missing')).toBeTruthy();
  expect(screen.getByText('unassigned')).toBeTruthy();
  expect(screen.getByText('chat-stray')).toBeTruthy();
});

test('clicking a chat row toggles its pane by tmux session', () => {
  const onToggle = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} onToggle={onToggle} />);

  fireEvent.click(screen.getByText('chat-1a2b3c4d'));

  expect(onToggle).toHaveBeenCalledWith('chat-1a2b3c4d', 'claude · chat-1a2b3c4d');
});

test('open panes are marked on their rows', () => {
  render(<Tree tree={fixture} openSessions={new Set(['chat-1a2b3c4d'])} {...defaults} />);

  expect(screen.getByText('chat-1a2b3c4d').className).toContain('open');
});

test('new-chat form submits project, workspace, profile, and prompt', () => {
  const onLaunch = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} onLaunch={onLaunch} />);

  fireEvent.click(screen.getByTitle('new chat in main'));
  fireEvent.change(screen.getByLabelText('profile'), { target: { value: 'codex' } });
  fireEvent.change(screen.getByLabelText('prompt'), { target: { value: 'fix the bug' } });
  fireEvent.click(screen.getByText('launch'));

  expect(onLaunch).toHaveBeenCalledWith('depot', 'main', 'codex', 'fix the bug');
});

test('new-chat form shows provider readiness and disables unavailable profiles', () => {
  const tree: TreeData = {
    ...fixture,
    profile_statuses: [
      {
        name: 'claude',
        provider: 'claude',
        agent: true,
        available: true,
        executable: '/usr/local/bin/claude',
        source: 'path',
        error: null,
      },
      {
        name: 'codex',
        provider: 'codex',
        agent: true,
        available: false,
        executable: null,
        source: null,
        error: 'Codex executable was not found',
      },
    ],
  };

  render(<Tree tree={tree} openSessions={new Set()} {...defaults} />);

  fireEvent.click(screen.getByTitle('new chat in main'));

  expect(screen.getByRole('option', { name: 'claude · ready' }).hasAttribute('disabled')).toBe(
    false,
  );
  expect(screen.getByRole('option', { name: 'codex · unavailable' }).hasAttribute('disabled')).toBe(
    true,
  );
  expect(screen.getByRole('status').textContent).toContain('Codex executable was not found');
});

test('missing workspaces get no new-chat control', () => {
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} />);

  expect(screen.queryByTitle('new chat in gone')).toBeNull();
});

test('closing a chat fires onCloseChat without toggling the pane', () => {
  const onToggle = vi.fn();
  const onCloseChat = vi.fn();
  render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...defaults}
      onToggle={onToggle}
      onCloseChat={onCloseChat}
    />,
  );

  fireEvent.click(screen.getByTitle('close chat-1a2b3c4d'));

  expect(onCloseChat).toHaveBeenCalledWith('uuid-1');
  expect(onToggle).not.toHaveBeenCalled();
});

test('archive fires onArchive; trash fires onTrash', () => {
  const onArchive = vi.fn();
  const onTrash = vi.fn();
  render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...defaults}
      onArchive={onArchive}
      onTrash={onTrash}
    />,
  );

  fireEvent.click(screen.getByTitle('archive main'));
  fireEvent.click(screen.getByTitle('trash main'));

  expect(onArchive).toHaveBeenCalledWith('depot', 'main');
  expect(onTrash).toHaveBeenCalledWith('depot', 'main');
});

test('an archived workspace shows unarchive, is dimmed, and sorts to the bottom', () => {
  const onUnarchive = vi.fn();
  const tree: TreeData = {
    projects: [
      {
        name: 'depot',
        repo: '/repo',
        dev: false,
        workspaces: [ws({ name: 'zzz-archived', archived: true }), ws({ name: 'aaa-live' })],
      },
    ],
    unassigned: [],
    profiles: [],
    terminal_profiles: [],
  };
  const { container } = render(
    <Tree tree={tree} openSessions={new Set()} {...defaults} onUnarchive={onUnarchive} />,
  );

  fireEvent.click(screen.getByTitle('unarchive zzz-archived'));
  expect(onUnarchive).toHaveBeenCalledWith('depot', 'zzz-archived');
  expect(screen.queryByTitle('archive zzz-archived')).toBeNull();
  expect(screen.getByText('zzz-archived').closest('.workspace')?.className).toContain('archived');
  expect(container.innerHTML.indexOf('aaa-live')).toBeLessThan(
    container.innerHTML.indexOf('zzz-archived'),
  );
});

test('the PR form submits title and body through onCreatePr', () => {
  const onCreatePr = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} onCreatePr={onCreatePr} />);

  fireEvent.click(screen.getByTitle('pr for main'));
  fireEvent.change(screen.getByLabelText('title'), { target: { value: 'Ship it' } });
  fireEvent.change(screen.getByLabelText('body'), { target: { value: 'the details' } });
  fireEvent.click(screen.getByText('create PR'));

  expect(onCreatePr).toHaveBeenCalledWith('depot', 'main', 'Ship it', 'the details');
});

test('a PR badge renders when provided', () => {
  render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...defaults}
      prBadges={{ 'depot/main': '#42 open' }}
    />,
  );

  expect(screen.getByText('#42 open')).toBeTruthy();
});

test('the new-workspace form submits branch, title, and objective', () => {
  const onCreateWorkspace = vi.fn();
  render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...defaults}
      onCreateWorkspace={onCreateWorkspace}
    />,
  );

  fireEvent.click(screen.getByTitle('new workspace in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/new' } });
  fireEvent.change(screen.getByLabelText('workspace title'), {
    target: { value: 'Build project onboarding' },
  });
  fireEvent.change(screen.getByLabelText('objective'), {
    target: { value: 'Add local and GitHub projects.' },
  });
  fireEvent.click(screen.getByText('create'));

  expect(onCreateWorkspace).toHaveBeenCalledWith(
    'depot',
    'feat/new',
    'Build project onboarding',
    'Add local and GitHub projects.',
  );
});

test('a run control fires onStartDev for a dev-capable workspace with no server', () => {
  const onStartDev = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} onStartDev={onStartDev} />);

  fireEvent.click(screen.getByTitle('run dev server in main'));

  expect(onStartDev).toHaveBeenCalledWith('depot', 'main');
});

test('a running dev server shows its port pill and stop control', () => {
  const onToggle = vi.fn();
  const onStopDev = vi.fn();
  const tree: TreeData = {
    ...fixture,
    projects: [
      {
        name: 'depot',
        repo: '/repo',
        dev: true,
        workspaces: [
          ws({
            name: 'main',
            dev_server: { session: 'dev-depot--main', state: 'running', port: 43123 },
          }),
        ],
      },
    ],
  };
  render(
    <Tree
      tree={tree}
      openSessions={new Set()}
      {...defaults}
      onToggle={onToggle}
      onStopDev={onStopDev}
    />,
  );

  expect(screen.queryByTitle('run dev server in main')).toBeNull();
  fireEvent.click(screen.getByText('dev :43123'));
  expect(onToggle).toHaveBeenCalledWith('dev-depot--main', 'dev · main');

  fireEvent.click(screen.getByTitle('stop dev server in main'));
  expect(onStopDev).toHaveBeenCalledWith('depot', 'main');
});

test('a crashed dev server renders a crashed pill', () => {
  const tree: TreeData = {
    ...fixture,
    projects: [
      {
        name: 'depot',
        repo: '/repo',
        dev: true,
        workspaces: [
          ws({
            name: 'main',
            dev_server: { session: 'dev-depot--main', state: 'crashed', port: 43123 },
          }),
        ],
      },
    ],
  };
  render(<Tree tree={tree} openSessions={new Set()} {...defaults} />);

  expect(screen.getByText('dev ✗')).toBeTruthy();
});

test('no run control for a project without a dev command', () => {
  const tree: TreeData = {
    ...fixture,
    projects: [{ name: 'depot', repo: '/repo', dev: false, workspaces: [ws({ name: 'main' })] }],
  };
  render(<Tree tree={tree} openSessions={new Set()} {...defaults} />);

  expect(screen.queryByTitle('run dev server in main')).toBeNull();
});

test('the diff and md controls open their panes for a live workspace', () => {
  const onOpenDiff = vi.fn();
  const onOpenMarkdown = vi.fn();
  render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...defaults}
      onOpenDiff={onOpenDiff}
      onOpenMarkdown={onOpenMarkdown}
    />,
  );

  fireEvent.click(screen.getByTitle('diff for main'));
  fireEvent.click(screen.getByTitle('markdown in main'));

  expect(onOpenDiff).toHaveBeenCalledWith('depot', 'main');
  expect(onOpenMarkdown).toHaveBeenCalledWith('depot', 'main');
});

test('a missing workspace gets no diff or md control', () => {
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} />);

  expect(screen.queryByTitle('diff for gone')).toBeNull();
  expect(screen.queryByTitle('markdown in gone')).toBeNull();
});

test('the terminal control launches the terminal profile', () => {
  const onLaunch = vi.fn();
  render(<Tree tree={fixture} openSessions={new Set()} {...defaults} onLaunch={onLaunch} />);

  fireEvent.click(screen.getByTitle('terminal in main'));

  expect(onLaunch).toHaveBeenCalledWith('depot', 'main', 'shell', '');
});

test('streamed setup output renders under its workspace', () => {
  const { container } = render(
    <Tree
      tree={fixture}
      openSessions={new Set()}
      {...defaults}
      setupLogs={{ 'depot/main': ['installing…', '✓ setup complete'] }}
    />,
  );

  expect(container.querySelector('.setup-log')?.textContent).toContain('✓ setup complete');
});
