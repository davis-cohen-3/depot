import { useEffect, useRef, useState } from 'react';
import { Terminal } from '@xterm/xterm';
import { FitAddon } from '@xterm/addon-fit';
import { WebglAddon } from '@xterm/addon-webgl';
import '@xterm/xterm/css/xterm.css';
import { CloseIcon } from './PaneIcons.tsx';
import { PaneMenu } from './PaneMenu.tsx';

const wsProto = () => (location.protocol === 'https:' ? 'wss:' : 'ws:');
const MAX_RECONNECT_ATTEMPTS = 5;

interface TerminalPaneProps {
  session: string;
  title: string;
  onClose: (session: string) => void;
  onEndSession?: () => void;
}

export function TerminalPane({ session, title, onClose, onEndSession }: TerminalPaneProps) {
  const holder = useRef<HTMLDivElement>(null);
  const [status, setStatus] = useState('connecting');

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

    const data = term.onData((chunk) => send(encoder.encode(chunk)));
    const observer = new ResizeObserver(() => {
      fit.fit();
      sendResize();
    });
    observer.observe(element);
    connect();

    return () => {
      disposed = true;
      clearTimeout(retry);
      observer.disconnect();
      data.dispose();
      ws?.close();
      term.dispose();
    };
  }, [session]);

  return (
    <section className="pane">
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
      <div className="pane-term" ref={holder} />
    </section>
  );
}
