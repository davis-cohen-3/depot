// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { SessionNode, Tree, WorktreeNode } from '../api.ts';
import { PhoneList } from './PhoneList.tsx';

// The classes styles.css sizes for a thumb, under @media (max-width: 720px). jsdom applies no
// stylesheet and matches no media query, so membership is what a unit test can assert; the
// rendered px are measured in the browser at 390px (see the spec's verification walkthrough).
const THUMB_SIZED = [
  'phone-add-project',
  'phone-status',
  'phone-new-worktree',
  'phone-card-head',
  'phone-session',
  'phone-launch-row',
];

function session(overrides: Partial<SessionNode> & { id: string }): SessionNode {
  return {
    project: 'smoke-screen',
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
    // Fresh by default so a fixture worktree is never folded into a stale group by accident;
    // a test that wants staleness passes a date of its own.
    touched_at: new Date().toISOString(),
    missing: false,
    sessions: [],
    dev_app: null,
    ...overrides,
  };
}

function treeOf(worktrees: WorktreeNode[], unassigned: SessionNode[] = []): Tree {
  return {
    projects: [{ name: 'smoke-screen', repo: '/repo', dev: true, worktrees }],
    unassigned_sessions: unassigned,
    launchers: [{ name: 'claude', launch: 'claude', provider: 'claude', kind: 'agent' }],
  };
}

const alpha = worktree({ name: 'alpha', sessions: [session({ id: 's1' })] });
const gamma = worktree({
  name: 'gamma',
  dirty: true,
  ahead: 2,
  dev_app: { session: 'dev-gamma', state: 'live', port: 43005 },
  sessions: [session({ id: 's2', worktree: 'gamma', launcher: 'codex' })],
});
const empty = worktree({ name: 'issue-2509' });

const handlers = {
  onOpenSession: vi.fn(),
  onOpenActions: vi.fn(),
  onNewWorktree: vi.fn(),
  onAddProject: vi.fn(),
  onReconnect: vi.fn(),
};

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

function renderList(tree: Tree | null, offline = false) {
  render(<PhoneList tree={tree} offline={offline} hidden={false} {...handlers} />);
}

test('each worktree is a card whose sessions sit inside it', () => {
  renderList(treeOf([alpha, gamma]));

  expect(screen.getByText('smoke-screen')).toBeTruthy();
  expect(screen.getByText('2 worktrees')).toBeTruthy();
  const card = screen.getByLabelText('Actions for alpha').closest('article');
  expect(card).toBeTruthy();
  expect(within(card as HTMLElement).getByLabelText('Open session claude in alpha')).toBeTruthy();
  expect(screen.getByLabelText('Open session codex in gamma')).toBeTruthy();
});

test('a session row opens its session and a card header opens the sheet', () => {
  renderList(treeOf([alpha]));

  fireEvent.click(screen.getByLabelText('Open session claude in alpha'));
  expect(handlers.onOpenSession).toHaveBeenCalledWith(
    expect.objectContaining({ id: 's1' }),
    'claude',
  );

  fireEvent.click(screen.getByLabelText('Actions for alpha'));
  expect(handlers.onOpenActions).toHaveBeenCalledWith('smoke-screen', 'alpha');
});

test('a card carries no action buttons beyond its header tap target', () => {
  renderList(treeOf([gamma]));
  const card = screen.getByLabelText('Actions for gamma').closest('article') as HTMLElement;

  const labels = [...card.querySelectorAll('button')].map((button) =>
    button.getAttribute('aria-label'),
  );
  expect(labels).toEqual(['Actions for gamma', 'Open session codex in gamma']);
});

test('the dev badge is display only on the phone', () => {
  renderList(treeOf([gamma]));

  const badge = screen.getByText(':43005');
  expect(badge.tagName).toBe('SPAN');
  expect(badge.closest('button')?.getAttribute('aria-label')).toBe('Actions for gamma');
});

test('a dirty worktree shows the warning dot and its ahead count', () => {
  renderList(treeOf([gamma]));
  const head = screen.getByLabelText('Actions for gamma');

  expect(head.querySelector('.phone-card-dirty')).toBeTruthy();
  expect(within(head).getByText('↑2')).toBeTruthy();
});

test('an empty worktree offers Launch a session', () => {
  renderList(treeOf([empty]));

  const launch = screen.getByLabelText('Launch a session in issue-2509');
  expect(launch.textContent).toContain('Launch a session');
  fireEvent.click(launch);
  expect(handlers.onOpenActions).toHaveBeenCalledWith('smoke-screen', 'issue-2509');
});

test('a missing worktree shows only its name and missing, with no sessions row', () => {
  renderList(treeOf([worktree({ name: 'ghost', missing: true })]));

  const head = screen.getByLabelText('Actions for ghost');
  expect(within(head).getByText('missing')).toBeTruthy();
  expect(screen.queryByLabelText('Launch a session in ghost')).toBeNull();
  expect(head.closest('article')?.querySelectorAll('button')).toHaveLength(1);
});

test('unassigned sessions render as one card', () => {
  renderList(treeOf([], [session({ id: 'u1', project: '', worktree: '', tmux_session: 'stray' })]));

  expect(screen.getByText('Unassigned')).toBeTruthy();
  const row = screen.getByLabelText('Open session claude · stray');
  expect(row.closest('article')).toBeTruthy();
});

test('every tap target carries a thumb-sized class', () => {
  renderList(treeOf([alpha, empty]), true);

  for (const button of document.querySelectorAll('button')) {
    const sized = [...button.classList].some((name) => THUMB_SIZED.includes(name));
    expect(sized, `${button.getAttribute('aria-label')} carries no thumb-sized class`).toBe(true);
  }
});

test('offline turns the status indicator into the way back online', () => {
  renderList(treeOf([alpha]), true);

  fireEvent.click(screen.getByLabelText('Reconnect'));
  expect(handlers.onReconnect).toHaveBeenCalled();
});

test('the new-worktree and add-project targets report their project', () => {
  renderList(treeOf([alpha]));

  fireEvent.click(screen.getByLabelText('New worktree in smoke-screen'));
  expect(handlers.onNewWorktree).toHaveBeenCalledWith('smoke-screen');

  fireEvent.click(screen.getByLabelText('Add project'));
  expect(handlers.onAddProject).toHaveBeenCalled();
});

test('no tree yet shows the loading line', () => {
  renderList(null);
  expect(screen.getByText('loading…')).toBeTruthy();
});
