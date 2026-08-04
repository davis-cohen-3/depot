// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import type { SessionNode, Tree as TreeData, WorktreeNode } from './api.ts';
import { Tree } from './components/Tree.tsx';

afterEach(cleanup);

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

function worktree(overrides: Partial<WorktreeNode> = {}): WorktreeNode {
  return {
    name: 'main',
    path: '/worktrees/main',
    branch: 'main',
    dirty: false,
    ahead: 0,
    behind: 0,
    missing: false,
    sessions: [session],
    dev_app: null,
    ...overrides,
  };
}

const tree: TreeData = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      dev: true,
      worktrees: [
        worktree({ dirty: true }),
        worktree({
          name: 'gone',
          path: null,
          branch: null,
          dirty: null,
          ahead: null,
          behind: null,
          missing: true,
          sessions: [],
        }),
      ],
    },
  ],
  unassigned_sessions: [
    { ...session, id: 'orphan-1', project: '', worktree: '', tmux_session: 'orphan-session' },
  ],
  launchers: [
    { name: 'codex', launch: 'codex', provider: 'codex', kind: 'agent' },
    { name: 'shell', launch: 'bash', provider: null, kind: 'terminal' },
  ],
};

const callbacks = {
  onToggle: vi.fn(),
  onLaunch: vi.fn(),
  onCloseSession: vi.fn(),
  onSelectWorktree: vi.fn(),
  onCreateWorktree: vi.fn(),
  onTrash: vi.fn(),
  onStartDev: vi.fn(),
  onStopDev: vi.fn(),
  onOpenDiff: vi.fn(),
  onOpenMarkdown: vi.fn(),
};

afterEach(() => Object.values(callbacks).forEach((callback) => callback.mockReset()));

test('renders projects, Git worktrees, sessions, and unassigned sessions', () => {
  render(<Tree tree={tree} openSessions={new Set()} {...callbacks} />);

  expect(screen.getByText('depot')).toBeTruthy();
  expect(screen.getByRole('button', { name: 'Open worktree main' })).toBeTruthy();
  expect(screen.getByText('session-main')).toBeTruthy();
  expect(screen.getByText('orphan-session')).toBeTruthy();
  expect(screen.getByText('unassigned sessions')).toBeTruthy();
  expect(screen.getByText('missing')).toBeTruthy();
  expect(screen.queryByText(/checkpoint|objective|archive|pull request/i)).toBeNull();
});

test('opening a session uses its tmux target and open state is visible', () => {
  render(<Tree tree={tree} openSessions={new Set(['session-main'])} {...callbacks} />);

  fireEvent.click(screen.getByText('session-main'));

  expect(callbacks.onToggle).toHaveBeenCalledWith('session-main', 'codex · session-main');
  expect(screen.getByText('session-main').closest('li')?.className).toContain('open');
});

test('launch picker sends only the selected launcher', () => {
  render(<Tree tree={tree} openSessions={new Set()} {...callbacks} />);

  fireEvent.click(screen.getByTitle('launch in main'));
  fireEvent.change(screen.getByLabelText('launcher'), { target: { value: 'shell' } });
  fireEvent.click(screen.getByText('launch'));

  expect(callbacks.onLaunch).toHaveBeenCalledWith('depot', 'main', 'shell');
});

test('session close and worktree selection remain separate actions', () => {
  render(<Tree tree={tree} openSessions={new Set()} {...callbacks} />);

  fireEvent.click(screen.getByTitle('close session-main'));
  fireEvent.click(screen.getByRole('button', { name: 'Open worktree main' }));

  expect(callbacks.onCloseSession).toHaveBeenCalledWith('session-1');
  expect(callbacks.onSelectWorktree).toHaveBeenCalledWith('depot', 'main');
});

test('worktree creation and operational controls are exposed', () => {
  render(<Tree tree={tree} openSessions={new Set()} {...callbacks} />);

  fireEvent.click(screen.getByTitle('new worktree in depot'));
  fireEvent.change(screen.getByLabelText('branch'), { target: { value: 'feat/new' } });
  fireEvent.click(screen.getByText('create worktree'));
  fireEvent.click(screen.getByTitle('diff for main'));
  fireEvent.click(screen.getByTitle('files in main'));
  fireEvent.click(screen.getByTitle('trash main'));

  expect(callbacks.onCreateWorktree).toHaveBeenCalledWith('depot', 'feat/new');
  expect(callbacks.onOpenDiff).toHaveBeenCalledWith('depot', 'main');
  expect(callbacks.onOpenMarkdown).toHaveBeenCalledWith('depot', 'main');
  expect(callbacks.onTrash).toHaveBeenCalledWith('depot', 'main');
});

test('dev app controls show state and use the selected worktree', () => {
  render(<Tree tree={tree} openSessions={new Set()} {...callbacks} />);
  fireEvent.click(screen.getByTitle('start dev app in main'));
  expect(callbacks.onStartDev).toHaveBeenCalledWith('depot', 'main');

  cleanup();
  render(
    <Tree
      tree={{
        ...tree,
        projects: [
          {
            ...tree.projects[0]!,
            worktrees: [
              worktree({ dev_app: { session: 'dev-depot--main', state: 'live', port: 43123 } }),
            ],
          },
        ],
      }}
      openSessions={new Set()}
      {...callbacks}
    />,
  );
  fireEvent.click(screen.getByTitle('open dev-depot--main'));
  fireEvent.click(screen.getByTitle('stop dev app in main'));
  expect(callbacks.onToggle).toHaveBeenCalledWith('dev-depot--main', 'dev · main');
  expect(callbacks.onStopDev).toHaveBeenCalledWith('depot', 'main');
});
