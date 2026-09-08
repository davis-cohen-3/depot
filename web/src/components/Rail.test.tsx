// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import type { SessionNode, Tree, WorktreeNode } from '../api.ts';
import { Rail } from './Rail.tsx';

afterEach(cleanup);

function session(overrides: Partial<SessionNode> & { id: string }): SessionNode {
  return {
    project: 'depot',
    worktree: 'alpha',
    tmux_session: `tmux-${overrides.id}`,
    launcher: 'claude',
    provider: 'claude',
    kind: 'agent',
    created_at: '2026-09-01T10:00:00Z',
    closed_at: null,
    last_seen_at: null,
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

const tree: Tree = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      dev: true,
      worktrees: [
        worktree({ name: 'alpha', sessions: [session({ id: 'a' }), session({ id: 'b' })] }),
        worktree({
          name: 'gamma',
          dirty: true,
          ahead: 2,
          dev_app: { session: 'dev-gamma', state: 'live', port: 43005 },
          sessions: [session({ id: 'c', worktree: 'gamma', launcher: 'shell', state: 'exited' })],
        }),
        worktree({ name: 'ghost', missing: true, path: null, branch: null, dirty: null }),
      ],
    },
  ],
  unassigned_sessions: [session({ id: 'stray', tmux_session: 'depot-stray' })],
  launchers: [],
};

const noop = () => {};

function renderRail(props: Partial<Parameters<typeof Rail>[0]> = {}) {
  const handlers = {
    onSelectWorktree: vi.fn(),
    onOpenSession: vi.fn(),
    onOpenDev: vi.fn(),
    onNewWorktree: vi.fn(),
    onAddProject: vi.fn(),
    onReconnect: vi.fn(),
  };
  render(
    <Rail
      tree={tree}
      selected={null}
      openSessions={new Set()}
      offline={false}
      {...handlers}
      {...props}
    />,
  );
  return handlers;
}

test('renders projects, worktrees and their sessions', () => {
  renderRail();
  expect(screen.getByText('depot')).toBeTruthy();
  expect(screen.getByLabelText('Select worktree alpha')).toBeTruthy();
  expect(screen.getByLabelText('Open session claude 1 in alpha')).toBeTruthy();
  expect(screen.getByLabelText('Open session claude 2 in alpha')).toBeTruthy();
  expect(screen.getByLabelText('Open session shell in gamma')).toBeTruthy();
});

test('a worktree row carries only its select control, plus the dev badge when there is one', () => {
  renderRail();
  const plain = screen.getByLabelText('Select worktree alpha').closest('.rail-worktree');
  expect(within(plain as HTMLElement).getAllByRole('button')).toHaveLength(1);

  const withDev = screen.getByLabelText('Select worktree gamma').closest('.rail-worktree');
  const buttons = within(withDev as HTMLElement).getAllByRole('button');
  expect(buttons.map((button) => button.getAttribute('aria-label'))).toEqual([
    'Select worktree gamma',
    'Open dev app in gamma',
  ]);
  expect(screen.getByLabelText('Open dev app in gamma').textContent).toBe(':43005');
});

test('a session row carries no buttons of its own', () => {
  renderRail();
  const row = screen.getByLabelText('Open session claude 1 in alpha');
  expect(within(row).queryAllByRole('button')).toHaveLength(0);
});

test('session rows show open, live and exited per the vocabulary', () => {
  renderRail({ openSessions: new Set(['tmux-a']) });
  const open = screen.getByLabelText('Open session claude 1 in alpha');
  expect(open.className).toContain('open');
  expect(within(open).getByText('open')).toBeTruthy();

  const live = screen.getByLabelText('Open session claude 2 in alpha');
  expect(within(live).getByText('live')).toBeTruthy();
  expect(live.querySelector('.rail-session-dot')?.getAttribute('data-state')).toBe('live');

  const exited = screen.getByLabelText('Open session shell in gamma');
  expect(within(exited).getByText('exited')).toBeTruthy();
  expect(exited.querySelector('.rail-session-dot')?.getAttribute('data-state')).toBe('exited');
});

test('a missing worktree shows "missing" and offers no dev badge', () => {
  renderRail();
  const row = screen.getByLabelText('Select worktree ghost').closest('.rail-worktree');
  expect(within(row as HTMLElement).getByText('missing')).toBeTruthy();
  expect(screen.queryByLabelText('Open dev app in ghost')).toBeNull();
});

test('a dirty worktree shows the warning dot and its ahead count', () => {
  renderRail();
  const row = screen.getByLabelText('Select worktree gamma').closest('.rail-worktree');
  expect((row as HTMLElement).querySelector('.rail-dirty-dot')).toBeTruthy();
  expect(within(row as HTMLElement).getByText('↑2')).toBeTruthy();
  const clean = screen.getByLabelText('Select worktree alpha').closest('.rail-worktree');
  expect((clean as HTMLElement).querySelector('.rail-dirty-dot')).toBeNull();
});

test('unassigned sessions are labelled with their tmux name', () => {
  renderRail();
  expect(screen.getByText('Unassigned')).toBeTruthy();
  expect(screen.getByLabelText('Open session claude · depot-stray')).toBeTruthy();
});

test('the selected worktree row is marked selected', () => {
  renderRail({ selected: { project: 'depot', worktree: 'gamma' } });
  expect(
    screen.getByLabelText('Select worktree gamma').closest('.rail-worktree')?.className,
  ).toContain('selected');
  expect(
    screen.getByLabelText('Select worktree alpha').closest('.rail-worktree')?.className,
  ).not.toContain('selected');
});

test('rows report their intent to the shell', () => {
  const handlers = renderRail();
  fireEvent.click(screen.getByLabelText('Select worktree alpha'));
  expect(handlers.onSelectWorktree).toHaveBeenCalledWith('depot', 'alpha');

  fireEvent.click(screen.getByLabelText('Open session claude 1 in alpha'));
  expect(handlers.onOpenSession).toHaveBeenCalledWith(
    expect.objectContaining({ id: 'a' }),
    'claude 1',
  );

  fireEvent.click(screen.getByLabelText('Open dev app in gamma'));
  expect(handlers.onOpenDev).toHaveBeenCalledWith('depot', 'gamma');

  fireEvent.click(screen.getByLabelText('New worktree in depot'));
  expect(handlers.onNewWorktree).toHaveBeenCalledWith('depot');

  fireEvent.click(screen.getByLabelText('Add project'));
  expect(handlers.onAddProject).toHaveBeenCalled();
});

test('offline swaps the live dot for a reconnect control', () => {
  const handlers = renderRail({ offline: true });
  expect(screen.getByText('offline')).toBeTruthy();
  fireEvent.click(screen.getByText('Reconnect'));
  expect(handlers.onReconnect).toHaveBeenCalled();
});

test('an empty tree renders the loading placeholder', () => {
  render(
    <Rail
      tree={null}
      selected={null}
      openSessions={new Set()}
      offline={false}
      onSelectWorktree={noop}
      onOpenSession={noop}
      onOpenDev={noop}
      onNewWorktree={noop}
      onAddProject={noop}
      onReconnect={noop}
    />,
  );
  expect(screen.getByText('loading…')).toBeTruthy();
});
