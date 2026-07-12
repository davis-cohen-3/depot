import { useCallback, useState } from 'react';

export interface Pane {
  session: string;
  title: string;
}

export function usePanes() {
  const [panes, setPanes] = useState<Pane[]>([]);

  const toggle = useCallback((session: string, title: string) => {
    setPanes((current) =>
      current.some((pane) => pane.session === session)
        ? current.filter((pane) => pane.session !== session)
        : [...current, { session, title }],
    );
  }, []);

  const close = useCallback((session: string) => {
    setPanes((current) => current.filter((pane) => pane.session !== session));
  }, []);

  return { panes, toggle, close };
}
