import type { Pane } from '../usePanes.ts';
import { TerminalPane } from './TerminalPane.tsx';
import { DiffPane } from './DiffPane.tsx';
import { MarkdownPane } from './MarkdownPane.tsx';

interface PaneGridProps {
  panes: Pane[];
  onClose: (id: string) => void;
}

export function PaneGrid({ panes, onClose }: PaneGridProps) {
  if (panes.length === 0) {
    return <main className="grid empty">select a chat from the tree</main>;
  }
  return (
    <main className="grid" data-count={panes.length}>
      {panes.map((pane) => {
        if (pane.kind === 'diff') {
          return (
            <DiffPane
              key={pane.id}
              paneId={pane.id}
              project={pane.project}
              workspace={pane.workspace}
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
              workspace={pane.workspace}
              title={pane.title}
              onClose={onClose}
            />
          );
        }
        return (
          <TerminalPane key={pane.id} session={pane.session} title={pane.title} onClose={onClose} />
        );
      })}
    </main>
  );
}
