// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, expect, test, vi } from 'vitest';
import type { Launcher, WorktreeNode } from '../api.ts';
import { ContextBar } from './ContextBar.tsx';

afterEach(cleanup);

const launchers: Launcher[] = [
  { name: 'shell', launch: 'zsh', provider: null, kind: 'terminal' },
  { name: 'claude', launch: 'claude', provider: 'claude', kind: 'agent' },
];

function worktree(overrides: Partial<WorktreeNode> = {}): WorktreeNode {
  return {
    name: 'cape-town',
    path: '/wt/cape-town',
    branch: 'davis/cape-town',
    dirty: true,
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

function renderBar(props: Partial<Parameters<typeof ContextBar>[0]> = {}) {
  const handlers = {
    onMenu: vi.fn(),
    onLaunch: vi.fn(),
    onStartDev: vi.fn(),
    onStopDev: vi.fn(),
    onOpenDiff: vi.fn(),
    onOpenFile: vi.fn(),
    onNewWorktree: vi.fn(),
    onTrash: vi.fn(),
  };
  const view = render(
    <ContextBar
      project="melting-v2"
      worktree={worktree()}
      launchers={launchers}
      devCapable
      diffOpen={false}
      fileOpen={false}
      menu={null}
      {...handlers}
      {...props}
    />,
  );
  return { ...handlers, view };
}

test('identifies the selected worktree and summarises git', () => {
  renderBar();
  expect(screen.getByText('melting-v2 / cape-town')).toBeTruthy();
  expect(screen.getByText('davis/cape-town')).toBeTruthy();
  expect(screen.getByText('uncommitted changes').className).toContain('warning');
});

test('reports a running dev app and its port', () => {
  renderBar({ worktree: worktree({ dev_app: { session: 'dev', state: 'live', port: 43377 } }) });
  expect(screen.getByText('dev app on :43377')).toBeTruthy();
  expect(screen.getByText('Stop dev')).toBeTruthy();
  expect(screen.queryByText('Start dev')).toBeNull();
});

test('a live dev app with no port yet is not reported as exited', () => {
  renderBar({ worktree: worktree({ dev_app: { session: 'dev', state: 'live', port: null } }) });
  expect(screen.getByText('dev app live')).toBeTruthy();
  expect(screen.queryByText('dev app exited')).toBeNull();
  expect(screen.getByText('Stop dev')).toBeTruthy();
});

test('an exited dev app says so', () => {
  renderBar({ worktree: worktree({ dev_app: { session: 'dev', state: 'exited', port: 43377 } }) });
  expect(screen.getByText('dev app exited')).toBeTruthy();
});

test('offers Start dev only for a dev-capable project with nothing running', () => {
  renderBar();
  expect(screen.getByText('Start dev')).toBeTruthy();
  cleanup();
  renderBar({ devCapable: false });
  expect(screen.queryByText('Start dev')).toBeNull();
});

test('the launch menu lists launchers by name and launches one', () => {
  const bar = renderBar({ menu: 'launch' });
  const items = screen.getAllByRole('menuitem');
  expect(items.map((item) => item.getAttribute('aria-label'))).toEqual([
    'Launch claude',
    'Launch shell',
  ]);
  fireEvent.click(screen.getByLabelText('Launch claude'));
  expect(bar.onLaunch).toHaveBeenCalledWith('claude');
});

test('Launch is disabled and explains itself when no launchers are configured', () => {
  renderBar({ launchers: [] });
  const button = screen.getByLabelText('Launch');
  expect((button as HTMLButtonElement).disabled).toBe(true);
  expect(button.getAttribute('title')).toBe('no launchers configured');
});

test('Diff and File report their pane state', () => {
  const bar = renderBar({ diffOpen: true });
  expect(screen.getByText('Diff').className).toContain('active');
  expect(screen.getByText('File').className).not.toContain('active');
  fireEvent.click(screen.getByText('Diff'));
  fireEvent.click(screen.getByText('File'));
  expect(bar.onOpenDiff).toHaveBeenCalled();
  expect(bar.onOpenFile).toHaveBeenCalled();
});

test('the more menu offers new worktree and trash', () => {
  const bar = renderBar({ menu: 'more' });
  fireEvent.click(screen.getByText('New worktree in melting-v2'));
  expect(bar.onNewWorktree).toHaveBeenCalled();
  const trash = screen.getByText('Trash cape-town');
  expect(trash.className).toContain('danger');
  fireEvent.click(trash);
  expect(bar.onTrash).toHaveBeenCalled();
});

test('the menu buttons toggle the shell menu state', () => {
  const bar = renderBar();
  fireEvent.click(screen.getByLabelText('Launch'));
  expect(bar.onMenu).toHaveBeenCalledWith('launch');
  fireEvent.click(screen.getByLabelText('More actions'));
  expect(bar.onMenu).toHaveBeenCalledWith('more');
  cleanup();
  const open = renderBar({ menu: 'more' });
  fireEvent.click(screen.getByLabelText('More actions'));
  expect(open.onMenu).toHaveBeenCalledWith(null);
});

test('a missing worktree disables everything but New worktree', () => {
  renderBar({
    menu: 'more',
    worktree: worktree({ missing: true, path: null, branch: null, dirty: null }),
  });
  expect(screen.getByText('checkout missing')).toBeTruthy();
  for (const label of ['Launch', 'Start dev', 'Diff', 'File']) {
    expect((screen.getByText(label).closest('button') as HTMLButtonElement).disabled).toBe(true);
  }
  expect((screen.getByText('Trash cape-town') as HTMLButtonElement).disabled).toBe(true);
  expect((screen.getByText('New worktree in melting-v2') as HTMLButtonElement).disabled).toBe(
    false,
  );
});
