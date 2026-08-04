import { useState } from 'react';
import type { SessionNode, Tree as TreeData, WorktreeNode } from '../api.ts';
import { LaunchForm } from './LaunchForm.tsx';

interface TreeProps {
  tree: TreeData;
  openSessions: ReadonlySet<string>;
  onToggle: (session: string, title: string) => void;
  onLaunch: (project: string, worktree: string, launcher: string) => void;
  onCloseSession: (sessionId: string) => void;
  onSelectWorktree: (project: string, worktree: string) => void;
  onCreateWorktree: (project: string, branch: string) => void;
  onTrash: (project: string, worktree: string) => void;
  onStartDev: (project: string, worktree: string) => void;
  onStopDev: (project: string, worktree: string) => void;
  onOpenDiff: (project: string, worktree: string) => void;
  onOpenMarkdown: (project: string, worktree: string) => void;
}

function sessionTitle(session: SessionNode): string {
  return `${session.provider ?? session.launcher ?? session.kind} · ${session.tmux_session}`;
}

function SessionRow({
  session,
  openSessions,
  onToggle,
  onCloseSession,
}: Pick<TreeProps, 'openSessions' | 'onToggle' | 'onCloseSession'> & { session: SessionNode }) {
  const open = openSessions.has(session.tmux_session);
  return (
    <li className={`chat-row${open ? ' open' : ''}${session.state === 'missing' ? ' dead' : ''}`}>
      <button
        className="session-link"
        onClick={() => onToggle(session.tmux_session, sessionTitle(session))}
      >
        <span className="state-dot" data-state={session.state} />
        <span>{session.tmux_session}</span>
        <span className="chat-meta">
          {session.launcher || session.kind}
          {session.provider ? ` · ${session.provider}` : ''}
        </span>
      </button>
      <button
        className="chat-close"
        title={`close ${session.tmux_session}`}
        onClick={() => onCloseSession(session.id)}
      >
        ✕
      </button>
    </li>
  );
}

function NewWorktreeForm({
  onSubmit,
  onCancel,
}: {
  onSubmit: (branch: string) => void;
  onCancel: () => void;
}) {
  const [branch, setBranch] = useState('');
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
      <div className="launch-actions">
        <button onClick={() => onSubmit(branch.trim())} disabled={!branch.trim()}>
          create worktree
        </button>
        <button onClick={onCancel}>cancel</button>
      </div>
    </div>
  );
}

function WorktreeRow({
  project,
  worktree,
  tree,
  openSessions,
  onToggle,
  onLaunch,
  onCloseSession,
  onSelectWorktree,
  onTrash,
  onStartDev,
  onStopDev,
  onOpenDiff,
  onOpenMarkdown,
}: Omit<TreeProps, 'tree' | 'onCreateWorktree'> & {
  project: string;
  worktree: WorktreeNode;
  tree: TreeData;
}) {
  const [launching, setLaunching] = useState(false);
  const canAct = !worktree.missing;
  const dev = worktree.dev_app;
  return (
    <li className={`workspace${worktree.missing ? ' missing' : ''}`}>
      <div className="workspace-row">
        <button
          className="workspace-link"
          aria-label={`Open worktree ${worktree.name}`}
          onClick={() => onSelectWorktree(project, worktree.name)}
        >
          {worktree.name}
        </button>
        {worktree.branch ? <span className="branch">{worktree.branch}</span> : null}
        {worktree.dirty ? <span className="dirty">●</span> : null}
        {worktree.missing ? <span className="branch">missing</span> : null}
        {dev ? (
          <button
            className={`dev-badge${dev.state === 'exited' ? ' crashed' : ''}`}
            title={`open ${dev.session}`}
            onClick={() => onToggle(dev.session, `dev · ${worktree.name}`)}
          >
            {dev.state === 'exited' ? 'dev ✗' : `dev${dev.port ? ` :${dev.port}` : ''}`}
          </button>
        ) : null}
        {canAct ? (
          <button
            className="ws-action"
            title={`launch in ${worktree.name}`}
            onClick={() => setLaunching((value) => !value)}
          >
            +
          </button>
        ) : null}
        {canAct ? (
          <button
            className="ws-action"
            title={`diff for ${worktree.name}`}
            onClick={() => onOpenDiff(project, worktree.name)}
          >
            diff
          </button>
        ) : null}
        {canAct ? (
          <button
            className="ws-action"
            title={`files in ${worktree.name}`}
            onClick={() => onOpenMarkdown(project, worktree.name)}
          >
            files
          </button>
        ) : null}
        {dev ? (
          <button
            className="ws-action"
            title={`stop dev app in ${worktree.name}`}
            onClick={() => onStopDev(project, worktree.name)}
          >
            ■
          </button>
        ) : tree.projects.find((candidate) => candidate.name === project)?.dev && canAct ? (
          <button
            className="ws-action"
            title={`start dev app in ${worktree.name}`}
            onClick={() => onStartDev(project, worktree.name)}
          >
            ▶
          </button>
        ) : null}
        <button
          className="ws-action ws-trash"
          title={`trash ${worktree.name}`}
          onClick={() => onTrash(project, worktree.name)}
        >
          🗑
        </button>
      </div>
      {launching ? (
        <LaunchForm
          launchers={tree.launchers}
          onSubmit={(launcher) => {
            setLaunching(false);
            onLaunch(project, worktree.name, launcher);
          }}
          onCancel={() => setLaunching(false)}
        />
      ) : null}
      <ul>
        {worktree.sessions.map((session) => (
          <SessionRow
            key={session.id}
            session={session}
            openSessions={openSessions}
            onToggle={onToggle}
            onCloseSession={onCloseSession}
          />
        ))}
      </ul>
    </li>
  );
}

function ProjectSection({
  project,
  tree,
  ...props
}: TreeProps & { project: TreeData['projects'][number] }) {
  const [creating, setCreating] = useState(false);
  return (
    <details open>
      <summary className="project-row">
        {project.name}
        <button
          className="ws-action"
          title={`new worktree in ${project.name}`}
          onClick={(event) => {
            event.preventDefault();
            setCreating((value) => !value);
          }}
        >
          +wt
        </button>
      </summary>
      {creating ? (
        <NewWorktreeForm
          onSubmit={(branch) => {
            setCreating(false);
            props.onCreateWorktree(project.name, branch);
          }}
          onCancel={() => setCreating(false)}
        />
      ) : null}
      <ul>
        {project.worktrees.map((worktree) => (
          <WorktreeRow
            key={worktree.name}
            project={project.name}
            worktree={worktree}
            tree={tree}
            {...props}
          />
        ))}
      </ul>
    </details>
  );
}

export function Tree(props: TreeProps) {
  const { tree } = props;
  return (
    <nav className="tree">
      {tree.projects.map((project) => (
        <ProjectSection key={project.name} {...props} project={project} />
      ))}
      {tree.unassigned_sessions.length > 0 ? (
        <details open>
          <summary className="project-row">unassigned sessions</summary>
          <ul>
            {tree.unassigned_sessions.map((session) => (
              <SessionRow key={session.id} session={session} {...props} />
            ))}
          </ul>
        </details>
      ) : null}
    </nav>
  );
}
