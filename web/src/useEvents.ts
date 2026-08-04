import { useEffect } from 'react';

const wsProto = () => (location.protocol === 'https:' ? 'wss:' : 'ws:');
const MAX_RECONNECT_ATTEMPTS = 5;

export interface DaemonEvent {
  type?: string;
  project?: string;
  worktree?: string;
  line?: string;
  code?: number;
}

/** Subscribe to /ws/events; onTreeChanged for tree deltas, onEvent for every other frame. */
export function useEvents(onTreeChanged: () => void, onEvent?: (event: DaemonEvent) => void) {
  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;
    let reconnectAttempts = 0;

    const connect = () => {
      ws = new WebSocket(`${wsProto()}//${location.host}/ws/events`);
      // refetch on every (re)connect: deltas fired while disconnected stay missed otherwise
      ws.onopen = () => {
        reconnectAttempts = 0;
        onTreeChanged();
      };
      ws.onmessage = (event) => {
        const data = JSON.parse(event.data as string) as DaemonEvent;
        if (data.type === 'tree_changed') onTreeChanged();
        else onEvent?.(data);
      };
      ws.onclose = () => {
        if (closed || reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) return;
        reconnectAttempts += 1;
        retry = setTimeout(connect, 1500);
      };
    };
    connect();

    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, [onTreeChanged, onEvent]);
}
