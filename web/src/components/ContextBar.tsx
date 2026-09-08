import type { WorktreeNode } from '../api.ts';
import type { Launcher } from '../api.ts';
import { gitSummary } from '../tree-model.ts';
import { LaunchMenu } from './LaunchMenu.tsx';

export type ContextMenu = 'launch' | 'more' | null;

interface ContextBarProps {
  project: string;
  worktree: WorktreeNode;
  launchers: Launcher[];
  devCapable: boolean;
  diffOpen: boolean;
  fileOpen: boolean;
  menu: ContextMenu;
  onMenu: (menu: ContextMenu) => void;
  onLaunch: (launcher: string) => void;
  onStartDev: () => void;
  onStopDev: () => void;
  onOpenDiff: () => void;
  onOpenFile: () => void;
  onNewWorktree: () => void;
  onTrash: () => void;
}

function Chevron() {
  return (
    <svg
      width="12"
      height="12"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d="M4 6l4 4 4-4" />
    </svg>
  );
}

function Ellipsis() {
  return (
    <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
      <circle cx="3.5" cy="8" r="1.4" />
      <circle cx="8" cy="8" r="1.4" />
      <circle cx="12.5" cy="8" r="1.4" />
    </svg>
  );
}

export function ContextBar({
  project,
  worktree,
  launchers,
  devCapable,
  diffOpen,
  fileOpen,
  menu,
  onMenu,
  onLaunch,
  onStartDev,
  onStopDev,
  onOpenDiff,
  onOpenFile,
  onNewWorktree,
  onTrash,
}: ContextBarProps) {
  const git = gitSummary(worktree);
  const dev = worktree.dev_app;
  // A missing checkout has no working tree to act on; only creating a sibling worktree still makes
  // sense, so every other control is inert rather than hidden.
  const inert = worktree.missing;

  return (
    <header
      className="context-bar"
      aria-label={`${project} / ${worktree.name}`}
      onKeyDown={(event) => {
        if (event.key === 'Escape') onMenu(null);
      }}
    >
      <div className="context-id">
        <span className="context-eyebrow truncate">
          {project} / {worktree.name}
        </span>
        <div className="context-facts">
          {worktree.branch ? (
            <span className="context-branch truncate">{worktree.branch}</span>
          ) : null}
          <span className={`context-git ${git.tone}`}>{git.text}</span>
          {dev ? (
            <span className="context-dev">
              {dev.state !== 'live'
                ? 'dev app exited'
                : dev.port
                  ? `dev app on :${dev.port}`
                  : 'dev app live'}
            </span>
          ) : null}
        </div>
      </div>
      <span className="spacer" />
      <div className="context-actions">
        <div className="menu-anchor">
          <button
            className="primary-button"
            aria-label="Launch"
            aria-expanded={menu === 'launch'}
            disabled={inert || launchers.length === 0}
            title={launchers.length === 0 ? 'no launchers configured' : undefined}
            onClick={() => onMenu(menu === 'launch' ? null : 'launch')}
          >
            Launch
            <Chevron />
          </button>
          {menu === 'launch' ? (
            <LaunchMenu launchers={launchers} variant="menu" onLaunch={onLaunch} />
          ) : null}
        </div>
        {dev ? (
          <button className="quiet-button" disabled={inert} onClick={onStopDev}>
            Stop dev
          </button>
        ) : devCapable ? (
          <button className="quiet-button" disabled={inert} onClick={onStartDev}>
            Start dev
          </button>
        ) : null}
        <button
          className={diffOpen ? 'quiet-button active' : 'quiet-button'}
          disabled={inert}
          onClick={onOpenDiff}
        >
          Diff
        </button>
        <button
          className={fileOpen ? 'quiet-button active' : 'quiet-button'}
          disabled={inert}
          onClick={onOpenFile}
        >
          File
        </button>
        <div className="menu-anchor">
          <button
            className="icon-button"
            aria-label="More actions"
            aria-expanded={menu === 'more'}
            onClick={() => onMenu(menu === 'more' ? null : 'more')}
          >
            <Ellipsis />
          </button>
          {menu === 'more' ? (
            <div className="menu" role="menu">
              <button className="menu-item" role="menuitem" onClick={onNewWorktree}>
                New worktree in {project}
              </button>
              <button
                className="menu-item danger"
                role="menuitem"
                disabled={inert}
                onClick={onTrash}
              >
                Trash {worktree.name}
              </button>
            </div>
          ) : null}
        </div>
      </div>
    </header>
  );
}
