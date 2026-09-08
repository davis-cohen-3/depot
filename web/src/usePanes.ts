import { useCallback, useState } from 'react';

export type PaneKind = 'terminal' | 'diff' | 'markdown';

// Terminals are an xterm-over-WS pane; diff/markdown are HTTP-fetched rendered content. A pane's
// `id` is its identity for open/close — for terminals it is the tmux session; for diff/markdown
// it is `kind:project/worktree`.
export type Pane =
  | { kind: 'terminal'; id: string; title: string; session: string }
  | { kind: 'diff'; id: string; title: string; project: string; worktree: string }
  | { kind: 'markdown'; id: string; title: string; project: string; worktree: string };

function isPane(value: unknown): value is Pane {
  if (!value || typeof value !== 'object') return false;
  const pane = value as Record<string, unknown>;
  if (typeof pane.id !== 'string' || typeof pane.title !== 'string') return false;
  if (pane.kind === 'terminal') return typeof pane.session === 'string';
  if (pane.kind !== 'diff' && pane.kind !== 'markdown') return false;
  return typeof pane.project === 'string' && typeof pane.worktree === 'string';
}

export function restorePanes(
  stored: string | null,
  liveSessions: ReadonlySet<string>,
  liveWorktrees: ReadonlySet<string>,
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
        : liveWorktrees.has(`${pane.project}/${pane.worktree}`),
    )
    .slice(0, 3);
}

export function usePanes() {
  const [panes, setPanes] = useState<Pane[]>([]);

  // Always admits, evicting the oldest pane when the deck is full, and never removes: a row click
  // shows its session rather than toggling it away, and a followed deep link must not be silently
  // dropped by a restored full layout.
  const open = useCallback((pane: Pane) => {
    setPanes((current) => {
      if (current.some((existing) => existing.id === pane.id)) return current;
      return [...(current.length >= 3 ? current.slice(1) : current), pane];
    });
  }, []);

  const close = useCallback((id: string) => {
    setPanes((current) => current.filter((pane) => pane.id !== id));
  }, []);

  const replace = useCallback((next: Pane[]) => {
    setPanes(next.slice(0, 3));
  }, []);

  return { panes, open, close, replace };
}
