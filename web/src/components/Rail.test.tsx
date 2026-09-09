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

// A fixed clock, so an age label is a value the test can name rather than a moving target.
const NOW = Date.parse('2026-09-08T12:00:00Z');
const TOUCHED = '2026-09-08T09:00:00Z';

function worktree(overrides: Partial<WorktreeNode> & { name: string }): WorktreeNode {
  return {
    path: `/worktrees/${overrides.name}`,
    branch: `feat/${overrides.name}`,
    dirty: false,
    ahead: 0,
    behind: 0,
    touched_at: TOUCHED,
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
        worktree({
          name: 'ghost',
          missing: true,
          path: null,
          branch: null,
          dirty: null,
          touched_at: null,
        }),
        worktree({ name: 'dead-one', touched_at: '2026-06-01T00:00:00Z' }),
        worktree({ name: 'dead-two', touched_at: '2026-07-01T00:00:00Z' }),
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
    onSelectMode: vi.fn(),
    onCheck: vi.fn(),
    onTrashChecked: vi.fn(),
  };
  render(
    <Rail
      tree={tree}
      selected={null}
      openSessions={new Set()}
      offline={false}
      now={NOW}
      selecting={false}
      checked={new Set()}
      trashing={false}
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
  // It has no checkout to date, so it sits in the stale group: open it first.
  fireEvent.click(screen.getByLabelText('Show 3 stale worktrees in depot'));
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
      now={NOW}
      selecting={false}
      checked={new Set()}
      trashing={false}
      onSelectMode={noop}
      onCheck={noop}
      onTrashChecked={noop}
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

test('every row carries its age, and a missing row carries none', () => {
  renderRail();
  const alpha = screen.getByLabelText('Select worktree alpha').closest('.rail-worktree');
  expect((alpha as HTMLElement).querySelector('.rail-age')?.textContent).toBe('3h');

  fireEvent.click(screen.getByLabelText('Show 3 stale worktrees in depot'));
  const dead = screen.getByLabelText('Select worktree dead-one').closest('.rail-worktree');
  expect((dead as HTMLElement).querySelector('.rail-age')?.textContent).toBe('3mo');
  const ghost = screen.getByLabelText('Select worktree ghost').closest('.rail-worktree');
  expect((ghost as HTMLElement).querySelector('.rail-age')).toBeNull();
});

test('the stale group starts collapsed, counts what it hides, and opens on click', () => {
  renderRail();
  const toggle = screen.getByLabelText('Show 3 stale worktrees in depot');
  expect(toggle.textContent).toContain('3 stale');
  expect(toggle.getAttribute('aria-expanded')).toBe('false');
  expect(screen.queryByLabelText('Select worktree dead-one')).toBeNull();
  // Active rows stay in tree order, above the divider.
  expect(screen.getByLabelText('Select worktree alpha')).toBeTruthy();
  expect(screen.getByLabelText('Select worktree gamma')).toBeTruthy();

  fireEvent.click(toggle);
  expect(
    screen.getByLabelText('Show 3 stale worktrees in depot').getAttribute('aria-expanded'),
  ).toBe('true');
  expect(screen.getByLabelText('Select worktree dead-one')).toBeTruthy();
  expect(screen.getByLabelText('Select worktree dead-two')).toBeTruthy();
  expect(screen.getByLabelText('Select worktree ghost')).toBeTruthy();
});

test('a stale row is muted with the stale class; an active one is not', () => {
  renderRail();
  fireEvent.click(screen.getByLabelText('Show 3 stale worktrees in depot'));
  expect(
    screen.getByLabelText('Select worktree dead-one').closest('.rail-worktree')?.className,
  ).toContain('stale');
  expect(
    screen.getByLabelText('Select worktree alpha').closest('.rail-worktree')?.className,
  ).not.toContain('stale');
});

test('a live session keeps a long-untouched worktree out of the stale group', () => {
  const live: Tree = {
    ...tree,
    projects: [
      {
        name: 'depot',
        repo: '/repo',
        dev: true,
        worktrees: [
          worktree({
            name: 'abu-dhabi',
            touched_at: '2026-06-01T00:00:00Z',
            sessions: [session({ id: 'live-one', worktree: 'abu-dhabi' })],
          }),
        ],
      },
    ],
  };
  renderRail({ tree: live });
  expect(screen.getByLabelText('Select worktree abu-dhabi')).toBeTruthy();
  expect(screen.queryByLabelText(/stale worktrees/)).toBeNull();
});

test('the selected worktree stays on the rail even once it goes stale', () => {
  renderRail({ selected: { project: 'depot', worktree: 'dead-one' } });
  const row = screen.getByLabelText('Select worktree dead-one').closest('.rail-worktree');
  expect(row?.className).toContain('selected');
  expect(row?.className).toContain('stale');
  // It is hoisted out of the group, so the divider counts only what is still hidden.
  expect(screen.getByLabelText('Show 2 stale worktrees in depot')).toBeTruthy();
  expect(screen.queryByLabelText('Select worktree dead-two')).toBeNull();
});

test('a project with nothing stale shows no divider', () => {
  const fresh: Tree = {
    ...tree,
    projects: [
      { name: 'depot', repo: '/repo', dev: true, worktrees: [worktree({ name: 'alpha' })] },
    ],
  };
  renderRail({ tree: fresh });
  expect(screen.queryByLabelText(/stale worktrees/)).toBeNull();
});

test('select mode opens every stale group and boxes only what can be trashed', () => {
  renderRail({ selecting: true });
  // No click needed: the rows you came to clear are the folded ones.
  expect(
    screen.getByLabelText('Show 3 stale worktrees in depot').getAttribute('aria-expanded'),
  ).toBe('true');
  expect(screen.getByLabelText('Select dead-one')).toBeTruthy();
  expect(screen.getByLabelText('Select alpha')).toBeTruthy();
  // A missing row has no checkout for the route to remove.
  expect(screen.queryByLabelText('Select ghost')).toBeNull();
  expect(screen.getByLabelText('Select worktree ghost')).toBeTruthy();
});

test('no checkboxes outside select mode', () => {
  renderRail();
  expect(screen.queryByLabelText('Select alpha')).toBeNull();
  expect(screen.queryByLabelText('Select worktrees')).toBeTruthy();
});

test('ticking a box reports the key and never moves the selection', () => {
  const handlers = renderRail({ selecting: true });
  fireEvent.click(screen.getByLabelText('Select dead-one'));
  expect(handlers.onCheck).toHaveBeenCalledWith(['depot/dead-one'], true);
  expect(handlers.onSelectWorktree).not.toHaveBeenCalled();
});

test('unticking a checked box reports it off', () => {
  const handlers = renderRail({ selecting: true, checked: new Set(['depot/dead-one']) });
  const box = screen.getByLabelText('Select dead-one') as HTMLInputElement;
  expect(box.checked).toBe(true);
  fireEvent.click(box);
  expect(handlers.onCheck).toHaveBeenCalledWith(['depot/dead-one'], false);
});

test("select all stale checks that project's stale, non-missing rows and nothing else", () => {
  const handlers = renderRail({ selecting: true });
  fireEvent.click(screen.getByLabelText('Select all stale in depot'));
  expect(handlers.onCheck).toHaveBeenCalledWith(['depot/dead-one', 'depot/dead-two'], true);
});

test('the footer counts the set, and Trash is dead until something is checked', () => {
  renderRail({ selecting: true });
  expect(screen.getByText('0 selected')).toBeTruthy();
  expect((screen.getByLabelText('Trash 0 worktrees') as HTMLButtonElement).disabled).toBe(true);

  cleanup();
  const handlers = renderRail({
    selecting: true,
    checked: new Set(['depot/dead-one', 'depot/dead-two']),
  });
  expect(screen.getByText('2 selected')).toBeTruthy();
  const trash = screen.getByLabelText('Trash 2 worktrees') as HTMLButtonElement;
  expect(trash.disabled).toBe(false);
  fireEvent.click(trash);
  expect(handlers.onTrashChecked).toHaveBeenCalled();
});

test('Trash is disabled while a batch is still running, Cancel is not', () => {
  const handlers = renderRail({
    selecting: true,
    trashing: true,
    checked: new Set(['depot/dead-one']),
  });
  expect((screen.getByLabelText('Trash 1 worktrees') as HTMLButtonElement).disabled).toBe(true);
  fireEvent.click(screen.getByText('Cancel'));
  expect(handlers.onSelectMode).toHaveBeenCalledWith(false);
});

test('the header control toggles select mode', () => {
  const handlers = renderRail();
  fireEvent.click(screen.getByLabelText('Select worktrees'));
  expect(handlers.onSelectMode).toHaveBeenCalledWith(true);

  cleanup();
  const on = renderRail({ selecting: true });
  fireEvent.click(screen.getByLabelText('Select worktrees'));
  expect(on.onSelectMode).toHaveBeenCalledWith(false);
});
