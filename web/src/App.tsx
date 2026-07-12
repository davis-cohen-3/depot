import { useCallback, useEffect, useState } from 'react';
import { closeChat, fetchTree, launchChat, type Tree as TreeData } from './api.ts';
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

  const handleLaunch = useCallback(
    (project: string, workspace: string, profile: string, prompt: string) => {
      launchChat(project, workspace, profile, prompt)
        .then((chat) => {
          toggle(chat.tmux_session, `${chat.profile} · ${chat.tmux_session}`);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [refresh, toggle],
  );

  const handleCloseChat = useCallback(
    (chatId: string) => {
      if (!window.confirm('Close this chat? Its tmux session will be killed.')) return;
      const session = tree?.projects
        .flatMap((project) => project.workspaces)
        .flatMap((workspace) => workspace.chats)
        .concat(tree.unassigned)
        .find((chat) => chat.id === chatId)?.tmux_session;
      closeChat(chatId)
        .then(() => {
          if (session) close(session);
          refresh();
        })
        .catch((cause: unknown) => setError(String(cause)));
    },
    [close, refresh, tree],
  );

  return (
    <div className="shell">
      <aside className="sidebar">
        <h1 className="brand">depot</h1>
        {error ? <p className="error">{error}</p> : null}
        {tree ? (
          <Tree
            tree={tree}
            openSessions={openSessions}
            onToggle={toggle}
            onLaunch={handleLaunch}
            onCloseChat={handleCloseChat}
          />
        ) : (
          <p className="loading">loading…</p>
        )}
      </aside>
      <PaneGrid panes={panes} onClose={close} />
    </div>
  );
}
