import type { ChatNode, Tree as TreeData } from '../api.ts';

interface TreeProps {
  tree: TreeData;
  openSessions: ReadonlySet<string>;
  onToggle: (session: string, title: string) => void;
}

function ChatRow({
  chat,
  openSessions,
  onToggle,
}: {
  chat: ChatNode;
  openSessions: ReadonlySet<string>;
  onToggle: TreeProps['onToggle'];
}) {
  const open = openSessions.has(chat.tmux_session);
  return (
    <li
      className={`chat-row${open ? ' open' : ''}${chat.live ? '' : ' dead'}`}
      onClick={() =>
        onToggle(chat.tmux_session, `${chat.profile || 'chat'} · ${chat.tmux_session}`)
      }
    >
      <span className="state-dot" data-state={chat.state} />
      {chat.tmux_session}
      <span className="chat-meta">{chat.profile}</span>
    </li>
  );
}

export function Tree({ tree, openSessions, onToggle }: TreeProps) {
  return (
    <nav className="tree">
      {tree.projects.map((project) => (
        <details key={project.name} open>
          <summary className="project-row">{project.name}</summary>
          <ul>
            {project.workspaces.map((workspace) => (
              <li
                key={workspace.name}
                className={workspace.missing ? 'workspace missing' : 'workspace'}
              >
                <div className="workspace-row">
                  {workspace.name}
                  {workspace.branch ? <span className="branch">{workspace.branch}</span> : null}
                  {workspace.dirty ? <span className="dirty">●</span> : null}
                  {workspace.missing ? <span className="branch">missing</span> : null}
                </div>
                <ul>
                  {workspace.chats.map((chat) => (
                    <ChatRow
                      key={chat.id}
                      chat={chat}
                      openSessions={openSessions}
                      onToggle={onToggle}
                    />
                  ))}
                </ul>
              </li>
            ))}
          </ul>
        </details>
      ))}
      {tree.unassigned.length > 0 ? (
        <details open>
          <summary className="project-row">unassigned</summary>
          <ul>
            {tree.unassigned.map((chat) => (
              <ChatRow key={chat.id} chat={chat} openSessions={openSessions} onToggle={onToggle} />
            ))}
          </ul>
        </details>
      ) : null}
    </nav>
  );
}
