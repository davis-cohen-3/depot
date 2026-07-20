import { useState } from 'react';
import type { ChatNode, Tree as TreeData, WorkspaceNode } from '../api.ts';

interface TreeProps {
  tree: TreeData;
  openSessions: ReadonlySet<string>;
  prBadges: Record<string, string>;
  setupLogs: Record<string, string[]>;
  onToggle: (session: string, title: string) => void;
  onLaunch: (project: string, workspace: string, profile: string, prompt: string) => void;
  onCloseChat: (chatId: string) => void;
  onSelectWorkspace: (project: string, workspace: string, memoryInitialized: boolean) => void;
  onCreateWorkspace: (project: string, branch: string, title: string, objective: string) => void;
  onArchive: (project: string, workspace: string) => void;
  onUnarchive: (project: string, workspace: string) => void;
  onTrash: (project: string, workspace: string) => void;
  onCreatePr: (project: string, workspace: string, title: string, body: string) => void;
  onStartDev: (project: string, workspace: string) => void;
  onStopDev: (project: string, workspace: string) => void;
  onOpenDiff: (project: string, workspace: string) => void;
  onOpenMarkdown: (project: string, workspace: string) => void;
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

function PrForm({
  onSubmit,
  onCancel,
}: {
  onSubmit: (title: string, body: string) => void;
  onCancel: () => void;
}) {
  const [title, setTitle] = useState('');
  const [body, setBody] = useState('');
  return (
    <div className="launch-form">
      <label>
        title
        <input value={title} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label>
        body
        <textarea
          value={body}
          placeholder="optional PR body"
          onChange={(event) => setBody(event.target.value)}
        />
      </label>
      <div className="launch-actions">
        <button onClick={() => onSubmit(title, body)} disabled={!title.trim()}>
          create PR
        </button>
        <button onClick={onCancel}>cancel</button>
      </div>
    </div>
  );
}

function NewWorkspaceForm({
  onSubmit,
  onCancel,
}: {
  onSubmit: (branch: string, title: string, objective: string) => void;
  onCancel: () => void;
}) {
  const [branch, setBranch] = useState('');
  const [title, setTitle] = useState('');
  const [objective, setObjective] = useState('');
  return (
    <div className="launch-form">
      <label>
        branch
        <input
          value={branch}
          placeholder="feat/thing"
          onChange={(event) => setBranch(event.target.value)}
        />
      </label>
      <label>
        workspace title
        <input
          value={title}
          placeholder="Investigate checkout race"
          onChange={(event) => setTitle(event.target.value)}
        />
      </label>
      <label>
        objective
        <textarea
          value={objective}
          placeholder="Find and fix duplicate charges."
          onChange={(event) => setObjective(event.target.value)}
        />
      </label>
      <div className="launch-actions">
        <button
          onClick={() => onSubmit(branch, title, objective)}
          disabled={!branch.trim() || !title.trim() || !objective.trim()}
        >
          create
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
  devCapable,
  openSessions,
  prBadge,
  setupLog,
  onToggle,
  onLaunch,
  onCloseChat,
  onSelectWorkspace,
  onArchive,
  onUnarchive,
  onTrash,
  onCreatePr,
  onStartDev,
  onStopDev,
  onOpenDiff,
  onOpenMarkdown,
}: {
  project: string;
  workspace: WorkspaceNode;
  tree: TreeData;
  devCapable: boolean;
  openSessions: ReadonlySet<string>;
  prBadge: string | undefined;
  setupLog: string[] | undefined;
  onToggle: TreeProps['onToggle'];
  onLaunch: TreeProps['onLaunch'];
  onCloseChat: TreeProps['onCloseChat'];
  onSelectWorkspace: TreeProps['onSelectWorkspace'];
  onArchive: TreeProps['onArchive'];
  onUnarchive: TreeProps['onUnarchive'];
  onTrash: TreeProps['onTrash'];
  onCreatePr: TreeProps['onCreatePr'];
  onStartDev: TreeProps['onStartDev'];
  onStopDev: TreeProps['onStopDev'];
  onOpenDiff: TreeProps['onOpenDiff'];
  onOpenMarkdown: TreeProps['onOpenMarkdown'];
}) {
  const [launching, setLaunching] = useState(false);
  const [pring, setPring] = useState(false);
  const canAct = !workspace.missing && !workspace.archived;
  const dev = workspace.dev_server;
  const terminalProfile = tree.terminal_profiles[0];
  const rowClass = ['workspace'];
  if (workspace.missing) rowClass.push('missing');
  if (workspace.archived) rowClass.push('archived');
  return (
    <li className={rowClass.join(' ')}>
      <div className="workspace-row">
        <button
          className="workspace-link"
          aria-label={`Open workspace ${workspace.name}`}
          onClick={() =>
            onSelectWorkspace(project, workspace.name, workspace.memory_initialized ?? false)
          }
        >
          {workspace.name}
        </button>
        {workspace.branch ? <span className="branch">{workspace.branch}</span> : null}
        {workspace.dirty ? <span className="dirty">●</span> : null}
        {workspace.missing ? <span className="branch">missing</span> : null}
        {prBadge ? <span className="pr-badge">{prBadge}</span> : null}
        {dev ? (
          <span
            className={`dev-badge${dev.state === 'crashed' ? ' crashed' : ''}${
              openSessions.has(dev.session) ? ' open' : ''
            }`}
            title={`open ${dev.session}`}
            onClick={() => onToggle(dev.session, `dev · ${workspace.name}`)}
          >
            {dev.state === 'crashed' ? 'dev ✗' : `dev${dev.port ? ` :${dev.port}` : ''}`}
          </span>
        ) : null}
        {canAct && tree.profiles.length > 0 ? (
          <button
            className="ws-action"
            title={`new chat in ${workspace.name}`}
            onClick={() => setLaunching((current) => !current)}
          >
            +
          </button>
        ) : null}
        {canAct ? (
          <button
            className="ws-action"
            title={`pr for ${workspace.name}`}
            onClick={() => setPring((current) => !current)}
          >
            pr
          </button>
        ) : null}
        {canAct ? (
          <button
            className="ws-action"
            title={`diff for ${workspace.name}`}
            onClick={() => onOpenDiff(project, workspace.name)}
          >
            diff
          </button>
        ) : null}
        {canAct ? (
          <button
            className="ws-action"
            title={`markdown in ${workspace.name}`}
            onClick={() => onOpenMarkdown(project, workspace.name)}
          >
            md
          </button>
        ) : null}
        {dev ? (
          <button
            className="ws-action"
            title={`stop dev server in ${workspace.name}`}
            onClick={() => onStopDev(project, workspace.name)}
          >
            ■
          </button>
        ) : devCapable && canAct ? (
          <button
            className="ws-action"
            title={`run dev server in ${workspace.name}`}
            onClick={() => onStartDev(project, workspace.name)}
          >
            ▶
          </button>
        ) : null}
        {canAct && terminalProfile ? (
          <button
            className="ws-action"
            title={`terminal in ${workspace.name}`}
            onClick={() => onLaunch(project, workspace.name, terminalProfile, '')}
          >
            term
          </button>
        ) : null}
        {workspace.archived ? (
          <button
            className="ws-action"
            title={`unarchive ${workspace.name}`}
            onClick={() => onUnarchive(project, workspace.name)}
          >
            ⇧
          </button>
        ) : (
          <button
            className="ws-action"
            title={`archive ${workspace.name}`}
            onClick={() => onArchive(project, workspace.name)}
          >
            ⇩
          </button>
        )}
        <button
          className="ws-action ws-trash"
          title={`trash ${workspace.name}`}
          onClick={() => onTrash(project, workspace.name)}
        >
          🗑
        </button>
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
      {pring ? (
        <PrForm
          onSubmit={(title, body) => {
            setPring(false);
            onCreatePr(project, workspace.name, title, body);
          }}
          onCancel={() => setPring(false)}
        />
      ) : null}
      {setupLog && setupLog.length > 0 ? (
        <pre className="setup-log">{setupLog.join('\n')}</pre>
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

function ProjectSection({
  project,
  tree,
  openSessions,
  prBadges,
  setupLogs,
  onCreateWorkspace,
  onToggle,
  onLaunch,
  onCloseChat,
  onSelectWorkspace,
  onArchive,
  onUnarchive,
  onTrash,
  onCreatePr,
  onStartDev,
  onStopDev,
  onOpenDiff,
  onOpenMarkdown,
}: {
  project: TreeData['projects'][number];
} & Omit<TreeProps, 'tree'> & { tree: TreeData }) {
  const [creating, setCreating] = useState(false);
  return (
    <details open>
      <summary className="project-row">
        {project.name}
        <button
          className="ws-action"
          title={`new workspace in ${project.name}`}
          onClick={(event) => {
            event.preventDefault();
            setCreating((current) => !current);
          }}
        >
          +ws
        </button>
      </summary>
      {creating ? (
        <NewWorkspaceForm
          onSubmit={(branch, title, objective) => {
            setCreating(false);
            onCreateWorkspace(project.name, branch, title, objective);
          }}
          onCancel={() => setCreating(false)}
        />
      ) : null}
      <ul>
        {[...project.workspaces]
          .sort((a, b) => Number(a.archived) - Number(b.archived))
          .map((workspace) => (
            <WorkspaceRow
              key={workspace.name}
              project={project.name}
              workspace={workspace}
              tree={tree}
              devCapable={project.dev}
              openSessions={openSessions}
              prBadge={prBadges[`${project.name}/${workspace.name}`]}
              setupLog={setupLogs[`${project.name}/${workspace.name}`]}
              onToggle={onToggle}
              onLaunch={onLaunch}
              onCloseChat={onCloseChat}
              onSelectWorkspace={onSelectWorkspace}
              onArchive={onArchive}
              onUnarchive={onUnarchive}
              onTrash={onTrash}
              onCreatePr={onCreatePr}
              onStartDev={onStartDev}
              onStopDev={onStopDev}
              onOpenDiff={onOpenDiff}
              onOpenMarkdown={onOpenMarkdown}
            />
          ))}
      </ul>
    </details>
  );
}

export function Tree(props: TreeProps) {
  const { tree, openSessions, onToggle, onCloseChat } = props;
  return (
    <nav className="tree">
      {tree.projects.map((project) => (
        <ProjectSection key={project.name} {...props} project={project} />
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
