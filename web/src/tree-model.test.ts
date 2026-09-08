import { expect, test } from 'vitest';
import type { SessionNode, Tree, WorktreeNode } from './api.ts';
import {
  allSessions,
  findSession,
  findWorktree,
  gitSummary,
  paneTitle,
  sessionLabels,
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
