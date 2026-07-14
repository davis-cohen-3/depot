// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { expect, test } from 'vitest';
import { usePanes, type Pane } from './usePanes.ts';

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
