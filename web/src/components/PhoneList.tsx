import type { ProjectNode, SessionNode, Tree, WorktreeNode } from '../api.ts';
import { sessionLabels, unassignedLabel } from '../tree-model.ts';

interface PhoneListProps {
  tree: Tree | null;
  offline: boolean;
  // Hidden, never unmounted, while a pane is full-screen: the list keeps its scroll position.
  hidden: boolean;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenActions: (project: string, worktree: string) => void;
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
      strokeWidth="1.8"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M8 3v10M3 8h10" />
    </svg>
  );
}

function ChevronIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M6 3l5 5-5 5" />
    </svg>
  );
}

function EllipsisIcon() {
  return (
    <svg width="16" height="16" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <circle cx="3.5" cy="8" r="1.5" />
      <circle cx="8" cy="8" r="1.5" />
      <circle cx="12.5" cy="8" r="1.5" />
    </svg>
  );
}

// The phone's home screen: projects → worktree cards → session rows. Cards carry no actions of
// their own — the header row is one tap target that opens the worktree's sheet — so every
// worktree action stays in exactly one place, as on the desktop context bar.
export function PhoneList({
  tree,
  offline,
  hidden,
  onOpenSession,
  onOpenActions,
  onNewWorktree,
  onAddProject,
  onReconnect,
}: PhoneListProps) {
  return (
    <div className="phone-list" hidden={hidden}>
      <header className="phone-header">
        <span className="phone-brand" />
        <span className="phone-brand-name">Depot</span>
        <span className="spacer" />
        {offline ? (
          // Automatic retries are capped, so past that the indicator is the way back online.
          <button className="phone-status offline" aria-label="Reconnect" onClick={onReconnect}>
            <span className="phone-status-dot" />
            offline
          </button>
        ) : (
          <span className="phone-status">
            <span className="phone-status-dot" />
            live
          </span>
        )}
        <button className="phone-add-project" aria-label="Add project" onClick={onAddProject}>
          <PlusIcon size={13} />
          Project
        </button>
      </header>
      <div className="phone-groups">
        {tree ? (
          tree.projects.map((project) => (
            <PhoneProject
              key={project.name}
              project={project}
              onOpenSession={onOpenSession}
              onOpenActions={onOpenActions}
              onNewWorktree={onNewWorktree}
            />
          ))
        ) : (
          <p className="loading">loading…</p>
        )}
        {tree && tree.unassigned_sessions.length > 0 ? (
          <section className="phone-group">
            <div className="phone-project">
              <span className="phone-project-name">Unassigned</span>
            </div>
            <article className="phone-card">
              {tree.unassigned_sessions.map((session) => (
                <PhoneSession
                  key={session.id}
                  session={session}
                  label={unassignedLabel(session)}
                  ariaLabel={`Open session ${unassignedLabel(session)}`}
                  onOpen={onOpenSession}
                />
              ))}
            </article>
          </section>
        ) : null}
      </div>
    </div>
  );
}

function PhoneProject({
  project,
  onOpenSession,
  onOpenActions,
  onNewWorktree,
}: {
  project: ProjectNode;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenActions: (project: string, worktree: string) => void;
  onNewWorktree: (project: string) => void;
}) {
  const count = project.worktrees.length;
  return (
    <section className="phone-group">
      <div className="phone-project">
        <span className="phone-project-name truncate">{project.name}</span>
        <span className="phone-project-count">
          {count} {count === 1 ? 'worktree' : 'worktrees'}
        </span>
        <span className="spacer" />
        <button
          className="phone-new-worktree"
          aria-label={`New worktree in ${project.name}`}
          onClick={() => onNewWorktree(project.name)}
        >
          <PlusIcon size={10} />
          worktree
        </button>
      </div>
      {count === 0 ? <p className="phone-empty">no worktrees</p> : null}
      {project.worktrees.map((worktree) => (
        <PhoneCard
          key={worktree.name}
          project={project.name}
          worktree={worktree}
          onOpenSession={onOpenSession}
          onOpenActions={onOpenActions}
        />
      ))}
    </section>
  );
}

function PhoneCard({
  project,
  worktree,
  onOpenSession,
  onOpenActions,
}: {
  project: string;
  worktree: WorktreeNode;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenActions: (project: string, worktree: string) => void;
}) {
  const labels = sessionLabels(worktree.sessions);
  const dev = worktree.dev_app;
  return (
    <article className="phone-card">
      <button
        className="phone-card-head"
        aria-label={`Actions for ${worktree.name}`}
        onClick={() => onOpenActions(project, worktree.name)}
      >
        <span className="phone-card-id">
          <span className="phone-card-name truncate">{worktree.name}</span>
          <span className="phone-card-branch truncate">
            {worktree.missing ? 'missing' : worktree.branch}
          </span>
        </span>
        <span className="spacer" />
        {worktree.dirty ? <span className="phone-card-dirty" title="uncommitted changes" /> : null}
        {worktree.ahead ? <span className="phone-card-ahead">↑{worktree.ahead}</span> : null}
        {dev && !worktree.missing ? (
          <span className={dev.state === 'exited' ? 'phone-card-dev exited' : 'phone-card-dev'}>
            {dev.port ? `:${dev.port}` : 'dev'}
          </span>
        ) : null}
        <span className="phone-card-more">
          <EllipsisIcon />
        </span>
      </button>
      {worktree.sessions.map((session) => {
        const label = labels.get(session.id) ?? session.launcher;
        return (
          <PhoneSession
            key={session.id}
            session={session}
            label={label}
            ariaLabel={`Open session ${label} in ${worktree.name}`}
            onOpen={onOpenSession}
          />
        );
      })}
      {worktree.sessions.length === 0 && !worktree.missing ? (
        <button
          className="phone-launch-row"
          aria-label={`Launch a session in ${worktree.name}`}
          onClick={() => onOpenActions(project, worktree.name)}
        >
          <PlusIcon size={12} />
          Launch a session
        </button>
      ) : null}
    </article>
  );
}

function PhoneSession({
  session,
  label,
  ariaLabel,
  onOpen,
}: {
  session: SessionNode;
  label: string;
  ariaLabel: string;
  onOpen: (session: SessionNode, label: string) => void;
}) {
  return (
    <button
      className="phone-session"
      data-state={session.state}
      aria-label={ariaLabel}
      onClick={() => onOpen(session, label)}
    >
      <span className="phone-session-dot" data-state={session.state} />
      <span className="truncate">{label}</span>
      <span className="spacer" />
      <span className="phone-session-state">{session.state}</span>
      <ChevronIcon />
    </button>
  );
}
