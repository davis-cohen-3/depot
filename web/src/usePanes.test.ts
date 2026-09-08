// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { expect, test } from 'vitest';
import { restorePanes, usePanes, type Pane } from './usePanes.ts';

const terminal = (session: string): Pane => ({
  kind: 'terminal',
  id: session,
  title: session,
  session,
});

test('open adds a pane; close removes it', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.open(terminal('session-a')));
  act(() => result.current.open(terminal('session-b')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['session-a', 'session-b']);

  act(() => result.current.close('session-a'));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['session-b']);
});

test('opening an already-open pane never closes it', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.open(terminal('session-a')));
  act(() => result.current.open(terminal('session-a')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['session-a']);
});

test('diff and markdown panes coexist with terminals, keyed by id', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.open(terminal('session-a')));
  act(() =>
    result.current.open({
      kind: 'diff',
      id: 'diff:depot/main',
      title: 'diff · main',
      project: 'depot',
      worktree: 'main',
    }),
  );
  act(() =>
    result.current.open({
      kind: 'markdown',
      id: 'md:depot/main',
      title: 'md · main',
      project: 'depot',
      worktree: 'main',
    }),
  );

  expect(result.current.panes.map((pane) => pane.kind)).toEqual(['terminal', 'diff', 'markdown']);

  act(() => result.current.close('diff:depot/main'));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['session-a', 'md:depot/main']);
});

test('open admits into a full deck by evicting the oldest pane', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.open(terminal('session-a')));
  act(() => result.current.open(terminal('session-b')));
  act(() => result.current.open(terminal('session-c')));
  act(() => result.current.open(terminal('session-d')));

  expect(result.current.panes.map((pane) => pane.id)).toEqual([
    'session-b',
    'session-c',
    'session-d',
  ]);

  act(() => result.current.open(terminal('session-c')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual([
    'session-b',
    'session-c',
    'session-d',
  ]);
});

test('replace caps a restored layout at three panes', () => {
  const { result } = renderHook(() => usePanes());

  act(() =>
    result.current.replace([
      terminal('session-a'),
      terminal('session-b'),
      terminal('session-c'),
      terminal('session-d'),
    ]),
  );
  expect(result.current.panes.map((pane) => pane.id)).toEqual([
    'session-a',
    'session-b',
    'session-c',
  ]);
});

test('restored layouts keep only live sessions and existing worktrees', () => {
  const stored = JSON.stringify([
    terminal('session-live'),
    terminal('session-stale'),
    {
      kind: 'diff',
      id: 'diff:depot/main',
      title: 'diff · main',
      project: 'depot',
      worktree: 'main',
    },
    {
      kind: 'markdown',
      id: 'md:depot/gone',
      title: 'md · gone',
      project: 'depot',
      worktree: 'gone',
    },
  ]);

  const restored = restorePanes(stored, new Set(['session-live']), new Set(['depot/main']));

  expect(restored.map((pane) => pane.id)).toEqual(['session-live', 'diff:depot/main']);
});

test('invalid persisted layout data restores an empty deck', () => {
  expect(restorePanes('{not json', new Set(), new Set())).toEqual([]);
  expect(restorePanes(JSON.stringify({ panes: [] }), new Set(), new Set())).toEqual([]);
});
