import type { Launcher, WorktreeNode } from '../api.ts';
import { LaunchMenu } from './LaunchMenu.tsx';

interface EmptyStageProps {
  project: string | null;
  worktree: WorktreeNode | null;
  launchers: Launcher[];
  onLaunch: (launcher: string) => void;
}

export function EmptyStage({ project, worktree, launchers, onLaunch }: EmptyStageProps) {
  if (!project || !worktree) {
    return (
      <div className="empty-stage">
        <p className="empty-idle">Select a worktree</p>
      </div>
    );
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
