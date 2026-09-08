import { useEffect, type ReactNode } from 'react';
import type { Launcher, WorktreeNode } from '../api.ts';
import { gitSummary } from '../tree-model.ts';
import { LaunchMenu } from './LaunchMenu.tsx';

interface SheetProps {
  label: string;
  onClose: () => void;
  children: ReactNode;
}

/** The phone's bottom-sheet shell: backdrop, grabber, Escape and a tap outside all close it. */
export function Sheet({ label, onClose, children }: SheetProps) {
  useEffect(() => {
    const onKey = (event: KeyboardEvent) => {
      if (event.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);

  return (
    <div
      className="sheet-backdrop"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div className="sheet" role="dialog" aria-label={label}>
        <span className="sheet-grabber" />
        {children}
      </div>
    </div>
  );
}

interface WorktreeSheetProps {
  project: string;
  worktree: WorktreeNode;
  launchers: Launcher[];
  devCapable: boolean;
  onLaunch: (launcher: string) => void;
  onOpenDev: () => void;
  onStartDev: () => void;
  onStopDev: () => void;
  onOpenDiff: () => void;
  onOpenFile: () => void;
  onNewWorktree: () => void;
  onTrash: () => void;
  onClose: () => void;
}

function Section({ title, children }: { title: string; children: ReactNode }) {
  return (
    <div className="sheet-section">
      <span className="eyebrow">{title}</span>
      {children}
    </div>
  );
}

// Every action for one worktree, in one place — the phone's answer to the desktop context bar.
export function WorktreeSheet({
  project,
  worktree,
  launchers,
  devCapable,
  onLaunch,
  onOpenDev,
  onStartDev,
  onStopDev,
  onOpenDiff,
  onOpenFile,
  onNewWorktree,
  onTrash,
  onClose,
}: WorktreeSheetProps) {
  const git = gitSummary(worktree);
  const dev = worktree.dev_app;
  // A missing checkout has no working tree to act on; creating a sibling worktree is all that
  // still makes sense, so every other control is inert rather than hidden — as on the desktop.
  const inert = worktree.missing;

  return (
    <Sheet label={`${worktree.name} actions`} onClose={onClose}>
      <div className="sheet-id">
        <span className="sheet-name truncate">{worktree.name}</span>
        <span className="sheet-path truncate">
          {project}
          {worktree.branch ? ` · ${worktree.branch}` : ''}
        </span>
        <span className={`sheet-git ${git.tone}`}>{git.text}</span>
      </div>

      <Section title="Launch">
        <LaunchMenu launchers={launchers} variant="buttons" disabled={inert} onLaunch={onLaunch} />
      </Section>

      {dev ? (
        <Section title="Dev app">
          <div className="sheet-dev">
            <button
              className="sheet-dev-open"
              aria-label={`Open dev app in ${worktree.name}`}
              disabled={inert}
              onClick={onOpenDev}
            >
              <span className={dev.state === 'live' ? 'sheet-dev-dot' : 'sheet-dev-dot exited'} />
              {dev.state === 'live' && dev.port ? `running on :${dev.port}` : dev.state}
            </button>
            <button className="sheet-dev-stop" disabled={inert} onClick={onStopDev}>
              Stop
            </button>
          </div>
        </Section>
      ) : devCapable ? (
        <Section title="Dev app">
          <button className="quiet-button" disabled={inert} onClick={onStartDev}>
            Start dev app
          </button>
        </Section>
      ) : null}

      <Section title="Open">
        <div className="sheet-grid">
          <button className="quiet-button" disabled={inert} onClick={onOpenDiff}>
            Diff
          </button>
          <button className="quiet-button" disabled={inert} onClick={onOpenFile}>
            File
          </button>
        </div>
      </Section>

      <Section title="Worktree">
        <div className="sheet-grid">
          <button className="quiet-button" onClick={onNewWorktree}>
            New worktree
          </button>
          <button className="quiet-button danger" disabled={inert} onClick={onTrash}>
            Trash {worktree.name}
          </button>
        </div>
      </Section>
    </Sheet>
  );
}
