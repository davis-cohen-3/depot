import type { Pane } from '../usePanes.ts';
import { TerminalPane, type PhoneChrome } from './TerminalPane.tsx';
import { DiffPane } from './DiffPane.tsx';
import { MarkdownPane } from './MarkdownPane.tsx';

interface PaneGridProps {
  panes: Pane[];
  // tmux sessions that belong to a session row, so a dev-app pane offers Close pane alone.
  endable: ReadonlySet<string>;
  onClose: (id: string) => void;
  onEndSession: (tmuxSession: string) => void;
  // Set only for the phone's single full-screen pane: back navigation for every kind, plus the
  // 56px header and key bar for a terminal.
  phone?: PhoneChrome;
}

export function PaneGrid({ panes, endable, onClose, onEndSession, phone }: PaneGridProps) {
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
              onBack={phone?.onBack}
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
              onBack={phone?.onBack}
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
            phone={phone}
          />
        );
      })}
    </main>
  );
}
