// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import type { Launcher, WorktreeNode } from '../api.ts';
import { WorktreeSheet } from './WorktreeSheet.tsx';

function worktree(overrides: Partial<WorktreeNode> & { name: string }): WorktreeNode {
  return {
    path: `/worktrees/${overrides.name}`,
    branch: `davis/${overrides.name}`,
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

const launchers: Launcher[] = [
  { name: 'claude', launch: 'claude', provider: 'claude', kind: 'agent' },
  { name: 'codex', launch: 'codex', provider: 'codex', kind: 'agent' },
  { name: 'shell', launch: 'zsh', provider: null, kind: 'terminal' },
];

const handlers = {
  onLaunch: vi.fn(),
  onOpenDev: vi.fn(),
  onStartDev: vi.fn(),
  onStopDev: vi.fn(),
  onOpenDiff: vi.fn(),
  onOpenFile: vi.fn(),
  onNewWorktree: vi.fn(),
  onTrash: vi.fn(),
  onClose: vi.fn(),
};

const capeTown = worktree({ name: 'cape-town', dirty: true });

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

function renderSheet(node: WorktreeNode = capeTown, devCapable = true) {
  render(
    <WorktreeSheet
      project="melting-v2"
      worktree={node}
      launchers={launchers}
      devCapable={devCapable}
      {...handlers}
    />,
  );
}

test('the sheet identifies its worktree and its git state', () => {
  renderSheet();

  const sheet = screen.getByRole('dialog', { name: 'cape-town actions' });
  expect(sheet.textContent).toContain('cape-town');
  expect(sheet.textContent).toContain('melting-v2 · davis/cape-town');
  expect(screen.getByText('uncommitted changes').className).toContain('warning');
});

test('each launcher button launches by name, first one primary', () => {
  renderSheet();

  const first = screen.getByLabelText('Launch claude');
  expect(first.className).toContain('primary-button');
  fireEvent.click(first);
  expect(handlers.onLaunch).toHaveBeenCalledWith('claude');

  fireEvent.click(screen.getByLabelText('Launch shell'));
  expect(handlers.onLaunch).toHaveBeenCalledWith('shell');
});

test('a running dev app opens its pane, with Stop beside it', () => {
  renderSheet(
    worktree({ name: 'cape-town', dev_app: { session: 'dev-ct', state: 'live', port: 43377 } }),
  );

  const open = screen.getByLabelText('Open dev app in cape-town');
  expect(open.textContent).toContain('running on :43377');
  fireEvent.click(open);
  expect(handlers.onOpenDev).toHaveBeenCalled();

  fireEvent.click(screen.getByText('Stop'));
  expect(handlers.onStopDev).toHaveBeenCalled();
  expect(handlers.onOpenDev).toHaveBeenCalledTimes(1);
});

test('an exited dev app says so and still opens its pane', () => {
  renderSheet(
    worktree({ name: 'cape-town', dev_app: { session: 'dev-ct', state: 'exited', port: null } }),
  );

  expect(screen.getByLabelText('Open dev app in cape-town').textContent).toContain('exited');
});

test('a dev-capable project with nothing running offers Start', () => {
  renderSheet();

  fireEvent.click(screen.getByText('Start dev app'));
  expect(handlers.onStartDev).toHaveBeenCalled();
});

test('a project with no dev command shows no dev section at all', () => {
  renderSheet(capeTown, false);

  expect(screen.queryByText('Dev app')).toBeNull();
  expect(screen.queryByText('Start dev app')).toBeNull();
});

test('Diff, File, New worktree and Trash each call their own handler', () => {
  renderSheet();

  fireEvent.click(screen.getByText('Diff'));
  fireEvent.click(screen.getByText('File'));
  fireEvent.click(screen.getByText('New worktree'));
  fireEvent.click(screen.getByText('Trash cape-town'));

  expect(handlers.onOpenDiff).toHaveBeenCalledTimes(1);
  expect(handlers.onOpenFile).toHaveBeenCalledTimes(1);
  expect(handlers.onNewWorktree).toHaveBeenCalledTimes(1);
  expect(handlers.onTrash).toHaveBeenCalledTimes(1);
});

test('a missing worktree leaves only New worktree enabled', () => {
  renderSheet(worktree({ name: 'ghost', missing: true }));

  const enabled = [...screen.getByRole('dialog').querySelectorAll('button')]
    .filter((button) => !button.disabled)
    .map((button) => button.textContent);
  expect(enabled).toEqual(['New worktree']);
  expect(screen.getByText('checkout missing').className).toContain('muted');
});

test('the backdrop closes the sheet, the sheet itself does not', () => {
  renderSheet();

  fireEvent.click(screen.getByRole('dialog'));
  expect(handlers.onClose).not.toHaveBeenCalled();

  const backdrop = screen.getByRole('dialog').parentElement as HTMLElement;
  fireEvent.click(backdrop);
  expect(handlers.onClose).toHaveBeenCalledTimes(1);
});

test('Escape closes the sheet', () => {
  renderSheet();

  fireEvent.keyDown(window, { key: 'Escape' });
  expect(handlers.onClose).toHaveBeenCalledTimes(1);
});
