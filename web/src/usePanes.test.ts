// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { expect, test } from 'vitest';
import { usePanes } from './usePanes.ts';

test('toggle opens then closes a pane; close removes it', () => {
  const { result } = renderHook(() => usePanes());

  act(() => result.current.toggle('chat-a', 'a'));
  act(() => result.current.toggle('chat-b', 'b'));
  expect(result.current.panes.map((pane) => pane.session)).toEqual(['chat-a', 'chat-b']);

  act(() => result.current.toggle('chat-a', 'a'));
  expect(result.current.panes.map((pane) => pane.session)).toEqual(['chat-b']);

  act(() => result.current.close('chat-b'));
  expect(result.current.panes).toEqual([]);
});
