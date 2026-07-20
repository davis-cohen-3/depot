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

test('toggle opens then closes a pane; close removes it', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.toggle(terminal('chat-a')));
  act(() => result.current.toggle(terminal('chat-b')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-a', 'chat-b']);

  act(() => result.current.toggle(terminal('chat-a')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-b']);

  act(() => result.current.close('chat-b'));
  expect(result.current.panes).toEqual([]);
});

test('open adds an absent pane and is a no-op when it is already open', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.open(terminal('chat-a')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-a']);

  act(() => result.current.open(terminal('chat-a')));
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-a']);
});

test('diff and markdown panes coexist with terminals, keyed by id', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.toggle(terminal('chat-a')));
  act(() =>
    result.current.toggle({
      kind: 'diff',
      id: 'diff:depot/main',
      title: 'diff · main',
      project: 'depot',
      workspace: 'main',
    }),
  );
  act(() =>
    result.current.toggle({
      kind: 'markdown',
      id: 'md:depot/main',
      title: 'md · main',
      project: 'depot',
      workspace: 'main',
    }),
  );

  expect(result.current.panes.map((pane) => pane.kind)).toEqual(['terminal', 'diff', 'markdown']);

  act(() =>
    result.current.toggle({
      kind: 'diff',
      id: 'diff:depot/main',
      title: 'x',
      project: 'depot',
      workspace: 'main',
    }),
  );
  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-a', 'md:depot/main']);
});

test('the compose deck keeps at most three deliberate panes', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.open(terminal('chat-a')));
  act(() => result.current.open(terminal('chat-b')));
  act(() => result.current.open(terminal('chat-c')));
  act(() => result.current.open(terminal('chat-d')));

  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-a', 'chat-b', 'chat-c']);
});

test('tree toggles cannot bypass the three-pane limit', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.toggle(terminal('chat-a')));
  act(() => result.current.toggle(terminal('chat-b')));
  act(() => result.current.toggle(terminal('chat-c')));
  act(() => result.current.toggle(terminal('chat-d')));

  expect(result.current.panes.map((pane) => pane.id)).toEqual(['chat-a', 'chat-b', 'chat-c']);
});

test('restored layouts keep only live sessions and existing workspaces', () => {
  const stored = JSON.stringify([
    terminal('chat-live'),
    terminal('chat-stale'),
    {
      kind: 'diff',
      id: 'diff:depot/main',
      title: 'diff · main',
      project: 'depot',
      workspace: 'main',
    },
    {
      kind: 'markdown',
      id: 'md:depot/gone',
      title: 'md · gone',
      project: 'depot',
      workspace: 'gone',
    },
  ]);

  const restored = restorePanes(stored, new Set(['chat-live']), new Set(['depot/main']));

  expect(restored.map((pane) => pane.id)).toEqual(['chat-live', 'diff:depot/main']);
});

test('invalid persisted layout data restores an empty deck', () => {
  expect(restorePanes('{not json', new Set(), new Set())).toEqual([]);
  expect(restorePanes(JSON.stringify({ panes: [] }), new Set(), new Set())).toEqual([]);
});
