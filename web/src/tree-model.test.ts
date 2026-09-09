import { expect, test } from 'vitest';
import type { SessionNode, Tree, WorktreeNode } from './api.ts';
import {
  allSessions,
  findSession,
  findWorktree,
  formatAge,
  gitSummary,
  isStale,
  liveWork,
  paneTitle,
  recentWorktrees,
  sessionLabels,
  STALE_AFTER_MS,
  unassignedLabel,
} from './tree-model.ts';

function session(overrides: Partial<SessionNode> & { id: string }): SessionNode {
  return {
    project: 'depot',
    worktree: 'main',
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

test('sessionLabels names a lone session by its launcher', () => {
  const labels = sessionLabels([session({ id: 'a' }), session({ id: 'b', launcher: 'shell' })]);
  expect(labels.get('a')).toBe('claude');
  expect(labels.get('b')).toBe('shell');
});

test('sessionLabels ordinals duplicates in created_at order', () => {
  const labels = sessionLabels([
    session({ id: 'late', created_at: '2026-09-01T12:00:00Z' }),
    session({ id: 'early', created_at: '2026-09-01T09:00:00Z' }),
    session({ id: 'shell', launcher: 'shell' }),
  ]);
  expect(labels.get('early')).toBe('claude 1');
  expect(labels.get('late')).toBe('claude 2');
  expect(labels.get('shell')).toBe('shell');
});

test('sessionLabels breaks a created_at tie by id', () => {
  const labels = sessionLabels([
    session({ id: 'b', created_at: '2026-09-01T10:00:00Z' }),
    session({ id: 'a', created_at: '2026-09-01T10:00:00Z' }),
  ]);
  expect(labels.get('a')).toBe('claude 1');
  expect(labels.get('b')).toBe('claude 2');
});

test('sessionLabels falls back to kind when the launcher is empty', () => {
  const labels = sessionLabels([
    session({ id: 'a', launcher: '' }),
    session({ id: 'b', launcher: '', kind: 'terminal' }),
  ]);
  expect(labels.get('a')).toBe('agent');
  expect(labels.get('b')).toBe('terminal');
});

test('unassignedLabel carries the tmux name', () => {
  expect(unassignedLabel(session({ id: 'a', tmux_session: 'depot-stray' }))).toBe(
    'claude · depot-stray',
  );
  expect(
    unassignedLabel(session({ id: 'b', launcher: '', kind: 'terminal', tmux_session: 'raw' })),
  ).toBe('terminal · raw');
});

test('paneTitle names each pane kind', () => {
  expect(paneTitle('terminal', 'claude 2', 'cape-town')).toBe('claude 2 · cape-town');
  expect(paneTitle('dev', '', 'cape-town')).toBe('dev · cape-town');
  expect(paneTitle('diff', '', 'cape-town')).toBe('diff · cape-town');
  expect(paneTitle('markdown', '', 'cape-town')).toBe('file · cape-town');
});

test('gitSummary reports missing, dirty, and clean', () => {
  expect(
    gitSummary(
      worktree({ name: 'gone', missing: true, path: null, branch: null, dirty: null, ahead: null }),
    ),
  ).toEqual({ text: 'checkout missing', tone: 'muted' });
  expect(gitSummary(worktree({ name: 'a', dirty: true }))).toEqual({
    text: 'uncommitted changes',
    tone: 'warning',
  });
  expect(gitSummary(worktree({ name: 'b' }))).toEqual({ text: 'clean', tone: 'ok' });
});

test('gitSummary appends ahead and behind only when nonzero', () => {
  expect(gitSummary(worktree({ name: 'a', ahead: 2 })).text).toBe('clean · ↑2');
  expect(gitSummary(worktree({ name: 'b', behind: 3 })).text).toBe('clean · ↓3');
  expect(gitSummary(worktree({ name: 'c', dirty: true, ahead: 1, behind: 4 })).text).toBe(
    'uncommitted changes · ↑1 · ↓4',
  );
  expect(gitSummary(worktree({ name: 'd', ahead: null, behind: null })).text).toBe('clean');
});

const tree: Tree = {
  projects: [
    {
      name: 'depot',
      repo: '/repo',
      dev: true,
      worktrees: [worktree({ name: 'main', sessions: [session({ id: 'a' })] })],
    },
    {
      name: 'other',
      repo: '/other',
      dev: false,
      worktrees: [worktree({ name: 'main', sessions: [session({ id: 'b', project: 'other' })] })],
    },
  ],
  unassigned_sessions: [session({ id: 'stray' })],
  launchers: [],
};

test('findWorktree resolves a project/worktree pair and nothing else', () => {
  expect(findWorktree(tree, 'depot', 'main')?.path).toBe('/worktrees/main');
  expect(findWorktree(tree, 'depot', 'nope')).toBeNull();
  expect(findWorktree(tree, 'nope', 'main')).toBeNull();
  expect(findWorktree(null, 'depot', 'main')).toBeNull();
});

test('allSessions spans every worktree plus the unassigned ones', () => {
  expect(allSessions(tree).map((entry) => entry.id)).toEqual(['a', 'b', 'stray']);
  expect(allSessions(null)).toEqual([]);
});

test('findSession looks up by id across the whole tree', () => {
  expect(findSession(tree, 'b')?.project).toBe('other');
  expect(findSession(tree, 'stray')?.id).toBe('stray');
  expect(findSession(tree, 'missing')).toBeNull();
});

const ago = (ms: number) => new Date(NOW - ms).toISOString();
const DAY = 86_400_000;

test('a worktree untouched past the cut is stale, one touched inside it is not', () => {
  expect(isStale(worktree({ name: 'dead', touched_at: ago(STALE_AFTER_MS) }), NOW)).toBe(true);
  expect(isStale(worktree({ name: 'older', touched_at: ago(78 * DAY) }), NOW)).toBe(true);
  expect(isStale(worktree({ name: 'fresh', touched_at: ago(STALE_AFTER_MS - 1) }), NOW)).toBe(
    false,
  );
  expect(isStale(worktree({ name: 'today', touched_at: ago(0) }), NOW)).toBe(false);
});

test('a live session keeps a worktree off the stale pile at any age', () => {
  const abandoned = { name: 'abu-dhabi', touched_at: ago(78 * DAY) };
  expect(isStale(worktree({ ...abandoned, sessions: [session({ id: 'a' })] }), NOW)).toBe(false);
  // An exited session is itself a leftover and says nothing about the worktree.
  expect(
    isStale(
      worktree({
        ...abandoned,
        sessions: [session({ id: 'a', live: false, state: 'exited' })],
      }),
      NOW,
    ),
  ).toBe(true);
});

test('a missing row has no checkout to date, so it counts as stale unless something is live', () => {
  const ghost = { name: 'ghost', missing: true, path: null, branch: null, touched_at: null };
  expect(isStale(worktree(ghost), NOW)).toBe(true);
  expect(isStale(worktree({ ...ghost, sessions: [session({ id: 'a' })] }), NOW)).toBe(false);
});

test('formatAge coarsens by the unit the reader cares about at that distance', () => {
  expect(formatAge(ago(0), NOW)).toBe('now');
  expect(formatAge(ago(59 * 60_000), NOW)).toBe('now');
  expect(formatAge(ago(60 * 60_000), NOW)).toBe('1h');
  expect(formatAge(ago(23 * 3_600_000), NOW)).toBe('23h');
  expect(formatAge(ago(DAY), NOW)).toBe('1d');
  expect(formatAge(ago(13 * DAY), NOW)).toBe('13d');
  expect(formatAge(ago(14 * DAY), NOW)).toBe('2w');
  expect(formatAge(ago(55 * DAY), NOW)).toBe('7w');
  expect(formatAge(ago(56 * DAY), NOW)).toBe('1mo');
  expect(formatAge(ago(78 * DAY), NOW)).toBe('2mo');
});

test('formatAge has nothing to say about a missing row', () => {
  expect(formatAge(null, NOW)).toBe('');
});

const treeOf = (worktrees: WorktreeNode[], unassigned: SessionNode[] = []): Tree => ({
  projects: [{ name: 'depot', repo: '/repo', dev: true, worktrees }],
  unassigned_sessions: unassigned,
  launchers: [],
});

test('liveWork lists every live session, assigned and unassigned, newest first', () => {
  const tree = treeOf(
    [
      worktree({
        name: 'main',
        sessions: [
          session({ id: 'old', created_at: '2026-09-01T08:00:00Z' }),
          session({ id: 'dead', created_at: '2026-09-01T23:00:00Z', live: false, state: 'exited' }),
          session({ id: 'new', created_at: '2026-09-01T20:00:00Z' }),
        ],
      }),
    ],
    [session({ id: 'stray', tmux_session: 'depot-stray', created_at: '2026-09-01T12:00:00Z' })],
  );

  const rows = liveWork(tree);

  expect(rows.map((row) => row.session.id)).toEqual(['new', 'stray', 'old']);
  expect(rows[0]?.title).toBe('claude 2 · main');
  expect(rows[0]?.meta).toBe('depot');
  // An unassigned row is named the way the rail names it, and says so.
  expect(rows[1]?.title).toBe('claude · depot-stray');
  expect(rows[1]?.meta).toBe('unassigned');
});

test('liveWork on an empty tree is empty', () => {
  expect(liveWork(null)).toEqual([]);
  expect(liveWork(treeOf([worktree({ name: 'quiet' })]))).toEqual([]);
});

test('recentWorktrees ranks by touch, skipping the stale and the missing', () => {
  const tree = treeOf([
    worktree({ name: 'oldest', touched_at: ago(9 * DAY) }),
    worktree({ name: 'dead', touched_at: ago(40 * DAY) }),
    worktree({ name: 'ghost', missing: true, path: null, branch: null, touched_at: null }),
    worktree({ name: 'newest', touched_at: ago(1000) }),
    worktree({ name: 'middle', touched_at: ago(2 * DAY) }),
  ]);

  expect(recentWorktrees(tree, NOW).map((row) => row.worktree.name)).toEqual([
    'newest',
    'middle',
    'oldest',
  ]);
  expect(recentWorktrees(tree, NOW)[0]?.project).toBe('depot');
});

test('recentWorktrees is capped so the stage stays a shortcut, not a second rail', () => {
  const tree = treeOf(
    Array.from({ length: 8 }, (_, index) =>
      worktree({ name: `w${index}`, touched_at: ago(index * 1000) }),
    ),
  );
  expect(recentWorktrees(tree, NOW)).toHaveLength(5);
  expect(recentWorktrees(tree, NOW, 2).map((row) => row.worktree.name)).toEqual(['w0', 'w1']);
});
