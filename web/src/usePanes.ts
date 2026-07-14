import { useCallback, useState } from 'react';

export type PaneKind = 'terminal' | 'diff' | 'markdown';

// Terminals are an xterm-over-WS pane; diff/markdown are HTTP-fetched rendered content. A pane's
// `id` is its identity for toggle/close — for terminals it is the tmux session (so existing
// close-by-session call sites keep working); for diff/markdown it is `kind:project/workspace`.
export type Pane =
  | { kind: 'terminal'; id: string; title: string; session: string }
  | { kind: 'diff'; id: string; title: string; project: string; workspace: string }
  | { kind: 'markdown'; id: string; title: string; project: string; workspace: string };

export function usePanes() {
  const [panes, setPanes] = useState<Pane[]>([]);

  const toggle = useCallback((pane: Pane) => {
    setPanes((current) =>
      current.some((existing) => existing.id === pane.id)
        ? current.filter((existing) => existing.id !== pane.id)
        : [...current, pane],
    );
  }, []);

  // Open-if-absent — unlike toggle, never removes. A deep link must surface a chat without
  // closing one that happens to be open already.
  const open = useCallback((pane: Pane) => {
    setPanes((current) =>
      current.some((existing) => existing.id === pane.id) ? current : [...current, pane],
    );
  }, []);

  const close = useCallback((id: string) => {
    setPanes((current) => current.filter((pane) => pane.id !== id));
  }, []);

  return { panes, toggle, open, close };
}
