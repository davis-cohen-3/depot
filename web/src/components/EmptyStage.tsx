import type { Launcher, SessionNode, Tree, WorktreeNode } from '../api.ts';
import { liveWork, recentWorktrees } from '../tree-model.ts';
import { LaunchMenu } from './LaunchMenu.tsx';

interface EmptyStageProps {
  project: string | null;
  worktree: WorktreeNode | null;
  launchers: Launcher[];
  /** The whole tree, for the no-selection branch: with nothing selected the stage is the way
      into the work, so it lists what is running instead of asking for a click on the rail. */
  tree: Tree | null;
  now: number;
  onLaunch: (launcher: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onSelectWorktree: (project: string, worktree: string) => void;
}

export function EmptyStage({
  project,
  worktree,
  launchers,
  tree,
  now,
  onLaunch,
  onOpenSession,
  onSelectWorktree,
}: EmptyStageProps) {
  if (!project || !worktree) {
    return <ActiveWork tree={tree} now={now} onOpen={onOpenSession} onSelect={onSelectWorktree} />;
  }
  return (
    <div className="empty-stage">
      <span className="empty-eyebrow">
        {project} / {worktree.name}
      </span>
      {worktree.missing ? (
        <h2 className="empty-heading">checkout missing</h2>
      ) : (
        <>
          <h2 className="empty-heading">Launch a session</h2>
          <LaunchMenu launchers={launchers} variant="buttons" onLaunch={onLaunch} />
          <p className="empty-hint">or open one from the rail</p>
        </>
      )}
    </div>
  );
}

function ActiveWork({
  tree,
  now,
  onOpen,
  onSelect,
}: {
  tree: Tree | null;
  now: number;
  onOpen: (session: SessionNode, label: string) => void;
  onSelect: (project: string, worktree: string) => void;
}) {
  const sessions = liveWork(tree);
  const recent = recentWorktrees(tree, now);
  if (sessions.length === 0 && recent.length === 0) {
    return (
      <div className="empty-stage">
        <p className="empty-idle">Select a worktree</p>
      </div>
    );
  }
  return (
    <div className="empty-stage active-work">
      {sessions.length > 0 ? (
        <section className="active-group">
          <h2 className="active-heading">Live sessions</h2>
          {sessions.map(({ session, label, title, meta }) => (
            <button
              key={session.tmux_session}
              className="active-row"
              aria-label={`Open ${title}`}
              onClick={() => onOpen(session, label)}
            >
              <span className="active-dot" data-state="live" />
              <span className="active-row-name truncate">{title}</span>
              <span className="spacer" />
              <span className="active-row-meta truncate">{meta}</span>
            </button>
          ))}
        </section>
      ) : null}
      {recent.length > 0 ? (
        <section className="active-group">
          <h2 className="active-heading">Recent worktrees</h2>
          {recent.map(({ project, worktree }) => (
            <button
              key={`${project}/${worktree.name}`}
              className="active-row"
              aria-label={`Go to ${worktree.name} in ${project}`}
              onClick={() => onSelect(project, worktree.name)}
            >
              <span className="active-row-name truncate">{worktree.name}</span>
              <span className="spacer" />
              <span className="active-row-meta truncate">
                {project} / {worktree.branch}
              </span>
            </button>
          ))}
        </section>
      ) : null}
    </div>
  );
}
