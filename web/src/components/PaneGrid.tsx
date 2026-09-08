import type { Pane } from '../usePanes.ts';
import { TerminalPane } from './TerminalPane.tsx';
import { DiffPane } from './DiffPane.tsx';
import { MarkdownPane } from './MarkdownPane.tsx';

interface PaneGridProps {
  panes: Pane[];
  // tmux sessions that belong to a session row, so a dev-app pane offers Close pane alone.
  endable: ReadonlySet<string>;
  onClose: (id: string) => void;
  onEndSession: (tmuxSession: string) => void;
}

export function PaneGrid({ panes, endable, onClose, onEndSession }: PaneGridProps) {
  return (
    <main className="grid" data-count={panes.length}>
      {panes.map((pane) => {
        if (pane.kind === 'diff') {
          return (
            <DiffPane
              key={pane.id}
              paneId={pane.id}
              project={pane.project}
              worktree={pane.worktree}
              title={pane.title}
              onClose={onClose}
            />
          );
        }
        if (pane.kind === 'markdown') {
          return (
            <MarkdownPane
              key={pane.id}
              paneId={pane.id}
              project={pane.project}
              worktree={pane.worktree}
              title={pane.title}
              onClose={onClose}
            />
          );
        }
        return (
          <TerminalPane
            key={pane.id}
            session={pane.session}
            title={pane.title}
            onClose={onClose}
            onEndSession={endable.has(pane.session) ? () => onEndSession(pane.session) : undefined}
          />
        );
      })}
    </main>
  );
}
