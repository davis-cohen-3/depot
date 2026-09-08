import type { ProjectNode, SessionNode, Tree, WorktreeNode } from '../api.ts';
import { sessionLabels, unassignedLabel } from '../tree-model.ts';

interface RailProps {
  tree: Tree | null;
  selected: { project: string; worktree: string } | null;
  openSessions: ReadonlySet<string>;
  offline: boolean;
  onSelectWorktree: (project: string, worktree: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenDev: (project: string, worktree: string) => void;
  onNewWorktree: (project: string) => void;
  onAddProject: () => void;
  onReconnect: () => void;
}

function PlusIcon({ size }: { size: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M8 3v10M3 8h10" />
    </svg>
  );
}

export function Rail({
  tree,
  selected,
  openSessions,
  offline,
  onSelectWorktree,
  onOpenSession,
  onOpenDev,
  onNewWorktree,
  onAddProject,
  onReconnect,
}: RailProps) {
  return (
    <aside className="rail">
      <div className="rail-header">
        <span className="rail-brand" />
        <span className="rail-title">Depot</span>
        <span className="spacer" />
        <span className={offline ? 'rail-status offline' : 'rail-status'}>
          <span className="rail-status-dot" />
          {offline ? 'offline' : 'live'}
        </span>
        {offline ? (
          <button className="quiet-button" onClick={onReconnect}>
            Reconnect
          </button>
        ) : null}
        <button className="quiet-button" aria-label="Add project" onClick={onAddProject}>
          <PlusIcon size={12} />
          Project
        </button>
      </div>
      <nav className="rail-list" aria-label="Projects">
        {tree ? (
          tree.projects.map((project) => (
            <ProjectGroup
              key={project.name}
              project={project}
              selected={selected}
              openSessions={openSessions}
              onSelectWorktree={onSelectWorktree}
              onOpenSession={onOpenSession}
              onOpenDev={onOpenDev}
              onNewWorktree={onNewWorktree}
            />
          ))
        ) : (
          <p className="loading">loading…</p>
        )}
        {tree && tree.unassigned_sessions.length > 0 ? (
          <section className="rail-group">
            <div className="rail-project">
              <span className="rail-project-name">Unassigned</span>
            </div>
            <div className="rail-sessions">
              {tree.unassigned_sessions.map((session) => (
                <SessionRow
                  key={session.id}
                  session={session}
                  label={unassignedLabel(session)}
                  ariaLabel={`Open session ${unassignedLabel(session)}`}
                  open={openSessions.has(session.tmux_session)}
                  onOpen={onOpenSession}
                />
              ))}
            </div>
          </section>
        ) : null}
      </nav>
    </aside>
  );
}

function ProjectGroup({
  project,
  selected,
  openSessions,
  onSelectWorktree,
  onOpenSession,
  onOpenDev,
  onNewWorktree,
}: {
  project: ProjectNode;
  selected: { project: string; worktree: string } | null;
  openSessions: ReadonlySet<string>;
  onSelectWorktree: (project: string, worktree: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenDev: (project: string, worktree: string) => void;
  onNewWorktree: (project: string) => void;
}) {
  return (
    <section className="rail-group">
      <div className="rail-project">
        <span className="rail-project-name truncate">{project.name}</span>
        <span className="spacer" />
        <button
          className="rail-new-worktree"
          aria-label={`New worktree in ${project.name}`}
          onClick={() => onNewWorktree(project.name)}
        >
          <PlusIcon size={10} />
          worktree
        </button>
      </div>
      <div className="rail-worktrees">
        {project.worktrees.length === 0 ? <p className="rail-empty">no worktrees</p> : null}
        {project.worktrees.map((worktree) => (
          <WorktreeRow
            key={worktree.name}
            project={project.name}
            worktree={worktree}
            selected={selected?.project === project.name && selected.worktree === worktree.name}
            openSessions={openSessions}
            onSelectWorktree={onSelectWorktree}
            onOpenSession={onOpenSession}
            onOpenDev={onOpenDev}
          />
        ))}
      </div>
    </section>
  );
}

function WorktreeRow({
  project,
  worktree,
  selected,
  openSessions,
  onSelectWorktree,
  onOpenSession,
  onOpenDev,
}: {
  project: string;
  worktree: WorktreeNode;
  selected: boolean;
  openSessions: ReadonlySet<string>;
  onSelectWorktree: (project: string, worktree: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenDev: (project: string, worktree: string) => void;
}) {
  const labels = sessionLabels(worktree.sessions);
  const dev = worktree.dev_app;
  const rowClass = ['rail-worktree', selected ? 'selected' : '', worktree.missing ? 'missing' : '']
    .filter(Boolean)
    .join(' ');
  return (
    <>
      <div className={rowClass}>
        <button
          className="rail-worktree-select"
          aria-label={`Select worktree ${worktree.name}`}
          onClick={() => onSelectWorktree(project, worktree.name)}
        >
          <span className="rail-worktree-name truncate">{worktree.name}</span>
          {worktree.missing ? (
            <span className="rail-missing">missing</span>
          ) : worktree.branch ? (
            <span className="rail-worktree-branch truncate">{worktree.branch}</span>
          ) : null}
          <span className="spacer" />
          {worktree.dirty ? <span className="rail-dirty-dot" title="uncommitted changes" /> : null}
          {worktree.ahead ? <span className="rail-ahead">↑{worktree.ahead}</span> : null}
        </button>
        {dev && !worktree.missing ? (
          <button
            className={dev.state === 'exited' ? 'rail-dev-badge exited' : 'rail-dev-badge'}
            aria-label={`Open dev app in ${worktree.name}`}
            onClick={() => onOpenDev(project, worktree.name)}
          >
            {dev.port ? `:${dev.port}` : 'dev'}
          </button>
        ) : null}
      </div>
      {worktree.sessions.length > 0 ? (
        <div className="rail-sessions">
          {worktree.sessions.map((session) => {
            const label = labels.get(session.id) ?? session.launcher;
            return (
              <SessionRow
                key={session.id}
                session={session}
                label={label}
                ariaLabel={`Open session ${label} in ${worktree.name}`}
                open={openSessions.has(session.tmux_session)}
                onOpen={onOpenSession}
              />
            );
          })}
        </div>
      ) : null}
    </>
  );
}

function SessionRow({
  session,
  label,
  ariaLabel,
  open,
  onOpen,
}: {
  session: SessionNode;
  label: string;
  ariaLabel: string;
  open: boolean;
  onOpen: (session: SessionNode, label: string) => void;
}) {
  return (
    <button
      className={open ? 'rail-session open' : 'rail-session'}
      data-state={session.state}
      aria-label={ariaLabel}
      onClick={() => onOpen(session, label)}
    >
      <span className="rail-session-dot" data-state={session.state} />
      <span className="truncate">{label}</span>
      <span className="spacer" />
      <span className="rail-session-state">{open ? 'open' : session.state}</span>
    </button>
  );
}
