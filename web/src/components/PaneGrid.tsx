import type { Pane } from '../usePanes.ts';
import { TerminalPane } from './TerminalPane.tsx';

interface PaneGridProps {
  panes: Pane[];
  onClose: (session: string) => void;
}

export function PaneGrid({ panes, onClose }: PaneGridProps) {
  if (panes.length === 0) {
    return <main className="grid empty">select a chat from the tree</main>;
  }
  return (
    <main className="grid" data-count={panes.length}>
      {panes.map((pane) => (
        <TerminalPane
          key={pane.session}
          session={pane.session}
          title={pane.title}
          onClose={onClose}
        />
      ))}
    </main>
  );
}
