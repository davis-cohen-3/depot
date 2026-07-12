import { useEffect } from 'react';

const wsProto = () => (location.protocol === 'https:' ? 'wss:' : 'ws:');

/** Subscribe to /ws/events; invokes onTreeChanged for every tree delta. */
export function useEvents(onTreeChanged: () => void) {
  useEffect(() => {
    let ws: WebSocket | null = null;
    let closed = false;
    let retry: ReturnType<typeof setTimeout> | undefined;

    const connect = () => {
      ws = new WebSocket(`${wsProto()}//${location.host}/ws/events`);
      // refetch on every (re)connect: deltas fired while disconnected stay missed otherwise
      ws.onopen = () => onTreeChanged();
      ws.onmessage = (event) => {
        const data = JSON.parse(event.data as string) as { type?: string };
        if (data.type === 'tree_changed') onTreeChanged();
      };
      ws.onclose = () => {
        if (!closed) retry = setTimeout(connect, 1500);
      };
    };
    connect();

    return () => {
      closed = true;
      clearTimeout(retry);
      ws?.close();
    };
  }, [onTreeChanged]);
}
