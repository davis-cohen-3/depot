// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, expect, test, vi } from 'vitest';

// A fake xterm that hands the test the data handler the pane installs, so "what the user typed"
// and "what the key bar tapped" arrive on the same path the real terminal uses.
const xterm = vi.hoisted(() => ({
  onData: null as ((chunk: string) => void) | null,
  applicationCursorKeysMode: false,
}));

vi.mock('@xterm/xterm', () => ({
  Terminal: class {
    cols = 80;
    rows = 24;
    modes = {
      get applicationCursorKeysMode() {
        return xterm.applicationCursorKeysMode;
      },
    };
    loadAddon() {}
    open() {}
    write() {}
    dispose() {}
    onData(handler: (chunk: string) => void) {
      xterm.onData = handler;
      return { dispose: () => {} };
    }
  },
}));
vi.mock('@xterm/addon-fit', () => ({
  FitAddon: class {
    fit() {}
  },
}));
vi.mock('@xterm/addon-webgl', () => ({ WebglAddon: class {} }));

class FakeSocket {
  static OPEN = 1;
  static opened: FakeSocket[] = [];
  readyState = FakeSocket.OPEN;
  binaryType = '';
  onopen: (() => void) | null = null;
  onmessage: ((event: MessageEvent) => void) | null = null;
  onclose: (() => void) | null = null;
  readonly sent: unknown[] = [];
  constructor(readonly url: string) {
    FakeSocket.opened.push(this);
  }
  send(data: unknown) {
    this.sent.push(data);
  }
  close() {
    this.readyState = 3;
  }
}

/** xterm's data handler fires outside React's event system, so its render must be flushed. */
function type(chunk: string) {
  act(() => xterm.onData?.(chunk));
}

function socket(index = 0): FakeSocket {
  const found = FakeSocket.opened[index];
  if (!found) throw new Error(`no socket opened at ${index}`);
  return found;
}

// Only the pty writes: the resize frames on the same socket are JSON strings. `instanceof
// Uint8Array` is unusable here — Node's TextEncoder and jsdom's global are different realms.
function bytes(index = 0): string[] {
  return socket(index)
    .sent.filter((frame): frame is ArrayBufferView => typeof frame !== 'string')
    .map((frame) => new TextDecoder().decode(frame));
}

import { TerminalPane } from './TerminalPane.tsx';

const onBack = vi.fn();

beforeEach(() => {
  FakeSocket.opened.length = 0;
  xterm.onData = null;
  xterm.applicationCursorKeysMode = false;
  vi.stubGlobal('WebSocket', FakeSocket);
  vi.stubGlobal(
    'ResizeObserver',
    class {
      observe() {}
      disconnect() {}
    },
  );
  vi.clearAllMocks();
});

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

function phonePane(session = 'tmux-a') {
  return (
    <TerminalPane
      session={session}
      title="claude 1 · cape-town"
      onClose={vi.fn()}
      phone={{
        label: 'claude 1',
        worktree: 'cape-town',
        meta: 'melting-v2 · davis/cape-town',
        onBack,
      }}
    />
  );
}

function renderPhonePane() {
  render(phonePane());
}

test('the phone header carries back, label, worktree, status dot and the pane menu', () => {
  renderPhonePane();

  expect(screen.getByLabelText('Back to list')).toBeTruthy();
  expect(screen.getByText('claude 1')).toBeTruthy();
  expect(screen.getByText('· cape-town')).toBeTruthy();
  expect(screen.getByText('melting-v2 · davis/cape-town')).toBeTruthy();
  expect(document.querySelector('.phone-pane-header .pane-status')).toBeTruthy();
  expect(screen.getByLabelText('Pane menu for claude 1 · cape-town')).toBeTruthy();

  fireEvent.click(screen.getByLabelText('Back to list'));
  expect(onBack).toHaveBeenCalled();
});

test('the desktop pane has neither the phone header nor the key bar', () => {
  render(<TerminalPane session="tmux-a" title="claude 1 · cape-town" onClose={vi.fn()} />);

  expect(screen.queryByLabelText('Back to list')).toBeNull();
  expect(screen.queryByLabelText('Terminal keys')).toBeNull();
  expect(screen.getByLabelText('Close claude 1 · cape-town')).toBeTruthy();
});

test('tapping esc and tab sends exactly their bytes', () => {
  renderPhonePane();

  fireEvent.pointerDown(screen.getByLabelText('esc'));
  fireEvent.pointerDown(screen.getByLabelText('tab'));

  expect(bytes()).toEqual(['\x1b', '\t']);
});

test('the arrow keys follow the terminal cursor-key mode', () => {
  renderPhonePane();

  fireEvent.pointerDown(screen.getByLabelText('up'));
  xterm.applicationCursorKeysMode = true;
  fireEvent.pointerDown(screen.getByLabelText('up'));

  expect(bytes()).toEqual(['\x1b[A', '\x1bOA']);
});

test('ctrl stays pressed until the next key, then releases', () => {
  renderPhonePane();
  const ctrl = screen.getByLabelText('ctrl');
  expect(ctrl.getAttribute('aria-pressed')).toBe('false');

  fireEvent.pointerDown(ctrl);
  expect(ctrl.getAttribute('aria-pressed')).toBe('true');
  expect(ctrl.className).toContain('pressed');
  expect(bytes()).toEqual([]);

  type('c');
  expect(bytes()).toEqual(['\x03']);
  expect(ctrl.getAttribute('aria-pressed')).toBe('false');

  type('c');
  expect(bytes()).toEqual(['\x03', 'c']);
});

test('a second ctrl tap disarms without sending anything', () => {
  renderPhonePane();
  const ctrl = screen.getByLabelText('ctrl');

  fireEvent.pointerDown(ctrl);
  fireEvent.pointerDown(ctrl);

  expect(ctrl.getAttribute('aria-pressed')).toBe('false');
  expect(bytes()).toEqual([]);
});

test('an armed ctrl applies to a key-bar tap as well as a keystroke', () => {
  renderPhonePane();

  fireEvent.pointerDown(screen.getByLabelText('ctrl'));
  fireEvent.pointerDown(screen.getByLabelText('esc'));

  expect(bytes()).toEqual(['\x1b']);
  expect(screen.getByLabelText('ctrl').getAttribute('aria-pressed')).toBe('false');
});

test('the socket target comes from the session prop, never from typed text', () => {
  renderPhonePane();

  expect(socket().url).toContain('/ws/term/tmux-a');
  type('../other');
  expect(FakeSocket.opened).toHaveLength(1);
  expect(bytes()).toEqual(['../other']);
});

test('a key-bar tap after teardown reaches nothing', () => {
  renderPhonePane();
  const esc = screen.getByLabelText('esc');
  cleanup();

  fireEvent.pointerDown(esc);

  expect(bytes()).toEqual([]);
});

test('a pending ctrl never crosses over to a different session', () => {
  const view = render(phonePane('tmux-a'));
  fireEvent.pointerDown(screen.getByLabelText('ctrl'));
  expect(screen.getByLabelText('ctrl').getAttribute('aria-pressed')).toBe('true');

  // A props update, not a remount: PaneGrid keys terminal panes on the session so this cannot
  // happen today, but the one-chunk guarantee must not depend on that.
  view.rerender(phonePane('tmux-b'));

  expect(screen.getByLabelText('ctrl').getAttribute('aria-pressed')).toBe('false');
  type('c');
  expect(bytes(1)).toEqual(['c']);
});
