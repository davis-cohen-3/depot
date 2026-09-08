import { useEffect, useRef, useState } from 'react';
import { Terminal } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import { WebglAddon } from '@xterm/addon-webgl';
import '@xterm/xterm/css/xterm.css';
import { keySequence, withStickyCtrl, type BarKey } from '../keybar.ts';
import { KeyBar } from './KeyBar.tsx';
import { BackIcon, CloseIcon } from './PaneIcons.tsx';
import { PaneMenu } from './PaneMenu.tsx';

const wsProto = () => (location.protocol === 'https:' ? 'wss:' : 'ws:');
const MAX_RECONNECT_ATTEMPTS = 5;

/** Full-screen phone chrome: the 56px header replaces the desktop one and the key bar appears. */
export interface PhoneChrome {
  label: string;
  worktree: string;
  meta: string;
  onBack: () => void;
}

interface TerminalPaneProps {
  session: string;
  title: string;
  onClose: (session: string) => void;
  onEndSession?: () => void;
  phone?: PhoneChrome;
}

export function TerminalPane({ session, title, onClose, onEndSession, phone }: TerminalPaneProps) {
  const holder = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState('connecting');
  // The pending sticky ctrl, held as the session it was armed for rather than a bare flag: an arm
  // belongs to one pty, so pointing this pane at another session drops it instead of converting
  // that session's next keystroke. Mirrored in a ref because the socket effect reads it on every
  // chunk and must not be re-run — that would drop the connection.
  const [armedFor, setArmedFor] = useState<string | null>(null);
  const armed = useRef<string | null>(null);
  const ctrlArmed = armedFor === session;
  // The single opening the chrome gets onto the pty: a closed set of named keys, assigned while
  // the socket lives and cleared on teardown. Nothing outside this component can put arbitrary
  // bytes on the wire, and a tap that lands after the pane is gone reaches nothing.
  const pressKey = useRef<((key: BarKey) => void) | null>(null);

  useEffect(() => {
    const element = holder.current;
    if (!element) return;

    const term = new Terminal({ fontSize: 13, scrollback: 5000 });
    const fit = new FitAddon();
    term.loadAddon(fit);
    term.open(element);
    try {
      term.loadAddon(new WebglAddon());
    } catch {
      // canvas/webgl unavailable (e.g. jsdom, old GPU) — DOM renderer is fine
    }
    fit.fit();

    const encoder = new TextEncoder();
    let ws: WebSocket | null = null;
    let disposed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let reconnectAttempts = 0;

    // The one write path to the pty. Every caller hands it bytes it produced itself; nothing
    // user-typed ever reaches the socket except as the keystrokes xterm reports.
    const send = (bytes: Uint8Array) => {
      if (ws?.readyState === WebSocket.OPEN) ws.send(bytes);
    };

    // Typed or tapped, every chunk consumes the pending ctrl before it is encoded. `session` here
    // is the effect's own, so an arm left over from another one is simply not armed.
    const sendChunk = (chunk: string) => {
      const next = withStickyCtrl(chunk, armed.current === session);
      armed.current = next.armed ? session : null;
      setArmedFor(armed.current);
      send(encoder.encode(next.data));
    };

    const sendResize = () => {
      if (ws?.readyState === WebSocket.OPEN) {
        ws.send(JSON.stringify({ type: 'resize', cols: term.cols, rows: term.rows }));
      }
    };

    const connect = () => {
      ws = new WebSocket(`${wsProto()}//${location.host}/ws/term/${encodeURIComponent(session)}`);
      ws.binaryType = 'arraybuffer';
      ws.onopen = () => {
        reconnectAttempts = 0;
        setStatus('live');
        sendResize();
      };
      ws.onmessage = (event) => term.write(new Uint8Array(event.data as ArrayBuffer));
      ws.onclose = () => {
        if (disposed) return;
        if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
          setStatus('offline');
          return;
        }
        reconnectAttempts += 1;
        setStatus('reconnecting');
        retry = setTimeout(connect, 1500);
      };
    };

    const data = term.onData(sendChunk);
    pressKey.current = (key) => sendChunk(keySequence(key, term.modes.applicationCursorKeysMode));
    const observer = new ResizeObserver(() => {
      fit.fit();
      sendResize();
    });
    observer.observe(element);
    connect();

    return () => {
      disposed = true;
      pressKey.current = null;
      clearTimeout(retry);
      observer.disconnect();
      data.dispose();
      ws?.close();
      term.dispose();
    };
  }, [session]);

  const toggleCtrl = () => {
    armed.current = ctrlArmed ? null : session;
    setArmedFor(armed.current);
  };

  return (
    <section className="pane">
      {phone ? (
        <header className="phone-pane-header">
          <button className="phone-pane-back" aria-label="Back to list" onClick={phone.onBack}>
            <BackIcon />
          </button>
          <div className="phone-pane-id">
            <span className="phone-pane-line">
              <span className={`pane-status ${status}`} title={status} />
              <span className="truncate">{phone.label}</span>
              <span className="phone-pane-worktree truncate">· {phone.worktree}</span>
            </span>
            <span className="phone-pane-meta truncate">{phone.meta}</span>
          </div>
          <PaneMenu title={title} onEndSession={onEndSession} onClose={() => onClose(session)} />
        </header>
      ) : (
        <header className="pane-header">
          <span className={`pane-status ${status}`} title={status} />
          <span className="pane-title">{title}</span>
          <span className="spacer" />
          <PaneMenu title={title} onEndSession={onEndSession} onClose={() => onClose(session)} />
          <button
            className="pane-icon"
            aria-label={`Close ${title}`}
            onClick={() => onClose(session)}
          >
            <CloseIcon />
          </button>
        </header>
      )}
      <div className="pane-term" ref={holder} />
      {phone ? (
        <KeyBar
          ctrlArmed={ctrlArmed}
          onKey={(key) => pressKey.current?.(key)}
          onToggleCtrl={toggleCtrl}
        />
      ) : null}
    </section>
  );
}
