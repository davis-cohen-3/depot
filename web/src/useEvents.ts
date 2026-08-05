import { useCallback, useEffect, useState } from 'react';

const wsProto = () => (location.protocol === 'https:' ? 'wss:' : 'ws:');
const MAX_RECONNECT_ATTEMPTS = 5;

export type EventsStatus = 'connecting' | 'online' | 'offline';

export interface EventsHandle {
  status: EventsStatus;
  reconnect: () => void;
}

export interface DaemonEvent {
  type?: string;
  project?: string;
  worktree?: string;
  line?: string;
  code?: number;
}

/** Subscribe to /ws/events; onTreeChanged for tree deltas, onEvent for every other frame.
 *
 * Automatic retries are capped (spec 06); once they are exhausted the hook reports 'offline'
 * so the UI can say the tree may be stale, and reconnect() is the user's manual fresh start. */
export function useEvents(
  onTreeChanged: () => void,
  onEvent?: (event: DaemonEvent) => void,
): EventsHandle {
  const [status, setStatus] = useState<EventsStatus>('connecting');
  const [generation, setGeneration] = useState(0);
  const reconnect = useCallback(() => {
    setStatus('connecting');
    setGeneration((current) => current + 1);
  }, []);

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
        setStatus('online');
        onTreeChanged();
      };
      ws.onmessage = (event) => {
        const data = JSON.parse(event.data as string) as DaemonEvent;
        if (data.type === 'tree_changed') onTreeChanged();
        else onEvent?.(data);
      };
      ws.onclose = () => {
        if (closed) return;
        if (reconnectAttempts >= MAX_RECONNECT_ATTEMPTS) {
          setStatus('offline');
          return;
        }
        reconnectAttempts += 1;
        setStatus('connecting');
        retry = setTimeout(connect, 1500);
      };
    };
    connect();

    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, [onTreeChanged, onEvent, generation]);

  return { status, reconnect };
}
