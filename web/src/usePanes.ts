import { useCallback, useState } from 'react';

export type PaneKind = 'terminal' | 'diff' | 'markdown';

// Terminals are an xterm-over-WS pane; diff/markdown are HTTP-fetched rendered content. A pane's
// `id` is its identity for toggle/close — for terminals it is the tmux session (so existing
// close-by-session call sites keep working); for diff/markdown it is `kind:project/workspace`.
export type Pane =
  | { kind: 'terminal'; id: string; title: string; session: string }
  | { kind: 'diff'; id: string; title: string; project: string; workspace: string }
  | { kind: 'markdown'; id: string; title: string; project: string; workspace: string };

function isPane(value: unknown): value is Pane {
  if (!value || typeof value !== 'object') return false;
  const pane = value as Record<string, unknown>;
  if (typeof pane.id !== 'string' || typeof pane.title !== 'string') return false;
  if (pane.kind === 'terminal') return typeof pane.session === 'string';
  if (pane.kind !== 'diff' && pane.kind !== 'markdown') return false;
  return typeof pane.project === 'string' && typeof pane.workspace === 'string';
}

export function restorePanes(
  stored: string | null,
  liveSessions: ReadonlySet<string>,
  liveWorkspaces: ReadonlySet<string>,
): Pane[] {
  let parsed: unknown;
  try {
    parsed = JSON.parse(stored ?? '[]');
  } catch {
    return [];
  }
  if (!Array.isArray(parsed)) return [];
  const panes = parsed.filter(isPane);
  return panes
    .filter((pane) =>
      pane.kind === 'terminal'
        ? liveSessions.has(pane.session)
        : liveWorkspaces.has(`${pane.project}/${pane.workspace}`),
    )
    .slice(0, 3);
}

export function usePanes() {
  const [panes, setPanes] = useState<Pane[]>([]);

  const toggle = useCallback((pane: Pane) => {
    setPanes((current) =>
      current.some((existing) => existing.id === pane.id)
        ? current.filter((existing) => existing.id !== pane.id)
        : current.length >= 3
          ? current
          : [...current, pane],
    );
  }, []);

  // Open-if-absent — unlike toggle, never removes. A deep link must surface a chat without
  // closing one that happens to be open already.
  const open = useCallback((pane: Pane) => {
    setPanes((current) =>
      current.some((existing) => existing.id === pane.id) || current.length >= 3
        ? current
        : [...current, pane],
    );
  }, []);

  const close = useCallback((id: string) => {
    setPanes((current) => current.filter((pane) => pane.id !== id));
  }, []);

  const replace = useCallback((next: Pane[]) => {
    setPanes(next.slice(0, 3));
  }, []);

  return { panes, toggle, open, close, replace };
}
