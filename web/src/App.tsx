import { useCallback, useEffect, useState } from 'react';
import { fetchTree, type Tree as TreeData } from './api.ts';
import { Tree } from './components/Tree.tsx';
import { PaneGrid } from './components/PaneGrid.tsx';
import { useEvents } from './useEvents.ts';
import { usePanes } from './usePanes.ts';

export function App() {
  const [tree, setTree] = useState<TreeData | null>(null);
  const [error, setError] = useState<string | null>(null);
  const { panes, toggle, close } = usePanes();

  const refresh = useCallback(() => {
    fetchTree()
      .then((data) => {
        setTree(data);
        setError(null);
      })
      .catch((cause: unknown) => setError(String(cause)));
  }, []);

  useEffect(refresh, [refresh]);
  useEvents(refresh);

  const openSessions = new Set(panes.map((pane) => pane.session));

  return (
    <div className="shell">
      <aside className="sidebar">
        <h1 className="brand">depot</h1>
        {error ? <p className="error">{error}</p> : null}
        {tree ? (
          <Tree tree={tree} openSessions={openSessions} onToggle={toggle} />
        ) : (
          <p className="loading">loading…</p>
        )}
      </aside>
      <PaneGrid panes={panes} onClose={close} />
    </div>
  );
}
