import { useState } from 'react';
import type { ChatNode, Tree as TreeData, WorkspaceNode } from '../api.ts';

interface TreeProps {
  tree: TreeData;
  openSessions: ReadonlySet<string>;
  onToggle: (session: string, title: string) => void;
  onLaunch: (project: string, workspace: string, profile: string, prompt: string) => void;
  onCloseChat: (chatId: string) => void;
}

function ChatRow({
  chat,
  openSessions,
  onToggle,
  onCloseChat,
}: {
  chat: ChatNode;
  openSessions: ReadonlySet<string>;
  onToggle: TreeProps['onToggle'];
  onCloseChat: TreeProps['onCloseChat'];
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
      <button
        className="chat-close"
        title={`close ${chat.tmux_session}`}
        onClick={(event) => {
          event.stopPropagation();
          onCloseChat(chat.id);
        }}
      >
        ✕
      </button>
    </li>
  );
}

function LaunchForm({
  profiles,
  onSubmit,
  onCancel,
}: {
  profiles: string[];
  onSubmit: (profile: string, prompt: string) => void;
  onCancel: () => void;
}) {
  const [profile, setProfile] = useState(profiles[0] ?? '');
  const [prompt, setPrompt] = useState('');
  return (
    <div className="launch-form">
      <label>
        profile
        <select value={profile} onChange={(event) => setProfile(event.target.value)}>
          {profiles.map((name) => (
            <option key={name} value={name}>
              {name}
            </option>
          ))}
        </select>
      </label>
      <label>
        prompt
        <textarea
          value={prompt}
          placeholder="optional initial prompt"
          onChange={(event) => setPrompt(event.target.value)}
        />
      </label>
      <div className="launch-actions">
        <button onClick={() => onSubmit(profile, prompt)} disabled={!profile}>
          launch
        </button>
        <button onClick={onCancel}>cancel</button>
      </div>
    </div>
  );
}

function WorkspaceRow({
  project,
  workspace,
  tree,
  openSessions,
  onToggle,
  onLaunch,
  onCloseChat,
}: {
  project: string;
  workspace: WorkspaceNode;
  tree: TreeData;
  openSessions: ReadonlySet<string>;
  onToggle: TreeProps['onToggle'];
  onLaunch: TreeProps['onLaunch'];
  onCloseChat: TreeProps['onCloseChat'];
}) {
  const [launching, setLaunching] = useState(false);
  return (
    <li className={workspace.missing ? 'workspace missing' : 'workspace'}>
      <div className="workspace-row">
        {workspace.name}
        {workspace.branch ? <span className="branch">{workspace.branch}</span> : null}
        {workspace.dirty ? <span className="dirty">●</span> : null}
        {workspace.missing ? <span className="branch">missing</span> : null}
        {!workspace.missing && tree.profiles.length > 0 ? (
          <button
            className="chat-new"
            title={`new chat in ${workspace.name}`}
            onClick={() => setLaunching((current) => !current)}
          >
            +
          </button>
        ) : null}
      </div>
      {launching ? (
        <LaunchForm
          profiles={tree.profiles}
          onSubmit={(profile, prompt) => {
            setLaunching(false);
            onLaunch(project, workspace.name, profile, prompt);
          }}
          onCancel={() => setLaunching(false)}
        />
      ) : null}
      <ul>
        {workspace.chats.map((chat) => (
          <ChatRow
            key={chat.id}
            chat={chat}
            openSessions={openSessions}
            onToggle={onToggle}
            onCloseChat={onCloseChat}
          />
        ))}
      </ul>
    </li>
  );
}

export function Tree({ tree, openSessions, onToggle, onLaunch, onCloseChat }: TreeProps) {
  return (
    <nav className="tree">
      {tree.projects.map((project) => (
        <details key={project.name} open>
          <summary className="project-row">{project.name}</summary>
          <ul>
            {project.workspaces.map((workspace) => (
              <WorkspaceRow
                key={workspace.name}
                project={project.name}
                workspace={workspace}
                tree={tree}
                openSessions={openSessions}
                onToggle={onToggle}
                onLaunch={onLaunch}
                onCloseChat={onCloseChat}
              />
            ))}
          </ul>
        </details>
      ))}
      {tree.unassigned.length > 0 ? (
        <details open>
          <summary className="project-row">unassigned</summary>
          <ul>
            {tree.unassigned.map((chat) => (
              <ChatRow
                key={chat.id}
                chat={chat}
                openSessions={openSessions}
                onToggle={onToggle}
                onCloseChat={onCloseChat}
              />
            ))}
          </ul>
        </details>
      ) : null}
    </nav>
  );
}
