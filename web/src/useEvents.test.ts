// @vitest-environment jsdom
import { act, renderHook } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';
import { useEvents } from './useEvents.ts';

class FakeWebSocket {
  static instances: FakeWebSocket[] = [];
  onopen: (() => void) | null = null;
  onmessage: ((event: { data: string }) => void) | null = null;
  onclose: (() => void) | null = null;
  closed = false;

  constructor(public url: string) {
    FakeWebSocket.instances.push(this);
  }

  close() {
    this.closed = true;
  }
}

beforeEach(() => {
  FakeWebSocket.instances = [];
  vi.useFakeTimers();
  vi.stubGlobal('WebSocket', FakeWebSocket);
});

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

test('refetches on open, on tree_changed, and reconnects after close', () => {
  const onTreeChanged = vi.fn();
  const { unmount } = renderHook(() => useEvents(onTreeChanged));

  const [first] = FakeWebSocket.instances;
  expect(first).toBeTruthy();

  act(() => first!.onopen?.());
  expect(onTreeChanged).toHaveBeenCalledTimes(1);

  act(() => first!.onmessage?.({ data: '{"type": "tree_changed"}' }));
  expect(onTreeChanged).toHaveBeenCalledTimes(2);

  act(() => first!.onmessage?.({ data: '{"type": "something_else"}' }));
  expect(onTreeChanged).toHaveBeenCalledTimes(2);

  act(() => first!.onclose?.());
  act(() => vi.advanceTimersByTime(1600));
  expect(FakeWebSocket.instances).toHaveLength(2);

  act(() => FakeWebSocket.instances[1]!.onopen?.());
  expect(onTreeChanged).toHaveBeenCalledTimes(3);

  unmount();
  expect(FakeWebSocket.instances[1]!.closed).toBe(true);

  act(() => FakeWebSocket.instances[1]!.onclose?.());
  act(() => vi.advanceTimersByTime(5000));
  expect(FakeWebSocket.instances).toHaveLength(2);
});

test('non-tree_changed frames are routed to onEvent', () => {
  const onEvent = vi.fn();
  renderHook(() => useEvents(() => {}, onEvent));

  act(() =>
    FakeWebSocket.instances[0]!.onmessage?.({
      data: '{"type": "tree_note", "project": "p", "worktree": "w", "line": "hi"}',
    }),
  );

  expect(onEvent).toHaveBeenCalledWith({
    type: 'tree_note',
    project: 'p',
    worktree: 'w',
    line: 'hi',
  });
});

test('stops reconnecting after a bounded number of failures and reports offline', () => {
  // stable callback: an inline lambda would re-run the effect on each status re-render
  const onTreeChanged = vi.fn();
  const { result } = renderHook(() => useEvents(onTreeChanged));

  for (let attempt = 0; attempt < 5; attempt += 1) {
    act(() => FakeWebSocket.instances.at(-1)?.onclose?.());
    act(() => vi.advanceTimersByTime(1500 * (attempt + 1)));
  }

  expect(FakeWebSocket.instances).toHaveLength(6);
  expect(result.current.status).toBe('connecting');

  act(() => FakeWebSocket.instances.at(-1)?.onclose?.());
  act(() => vi.advanceTimersByTime(10000));
  expect(FakeWebSocket.instances).toHaveLength(6);
  expect(result.current.status).toBe('offline');
});

test('reconnect() starts a fresh socket after retries are exhausted', () => {
  const onTreeChanged = vi.fn();
  const { result } = renderHook(() => useEvents(onTreeChanged));

  for (let attempt = 0; attempt < 6; attempt += 1) {
    act(() => FakeWebSocket.instances.at(-1)?.onclose?.());
    act(() => vi.advanceTimersByTime(1500));
  }
  expect(result.current.status).toBe('offline');
  expect(FakeWebSocket.instances).toHaveLength(6);

  act(() => result.current.reconnect());
  expect(FakeWebSocket.instances).toHaveLength(7);
  expect(result.current.status).toBe('connecting');

  act(() => FakeWebSocket.instances.at(-1)!.onopen?.());
  expect(result.current.status).toBe('online');
});
