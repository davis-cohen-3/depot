import type { SessionNode, Tree, WorktreeNode } from './api.ts';

export type PaneTitleKind = 'terminal' | 'dev' | 'diff' | 'markdown';
export type GitTone = 'ok' | 'warning' | 'muted';

// A session is named by what was launched, not by its tmux id. `launcher` is the registry key the
// user chose; `kind` only stands in for rows written before a launcher existed.
function labelKey(session: SessionNode): string {
  return session.launcher || session.kind;
}

// created_at is an ISO-8601 UTC string, so lexical order is chronological; `id` only breaks ties
// so that two sessions launched in the same second keep a stable ordinal across refreshes.
export function byAge(a: SessionNode, b: SessionNode): number {
  return a.created_at === b.created_at
    ? a.id.localeCompare(b.id)
    : a.created_at.localeCompare(b.created_at);
}

/** Session id → display label, ordinal-suffixed only where one launcher appears more than once. */
export function sessionLabels(sessions: readonly SessionNode[]): Map<string, string> {
  const groups = new Map<string, SessionNode[]>();
  for (const session of sessions) {
    const key = labelKey(session);
    const group = groups.get(key);
    if (group) group.push(session);
    else groups.set(key, [session]);
  }
  const labels = new Map<string, string>();
  for (const [key, group] of groups) {
    group.sort(byAge);
    for (const [index, session] of group.entries()) {
      labels.set(session.id, group.length > 1 ? `${key} ${index + 1}` : key);
    }
  }
  return labels;
}

/** Sessions with no project/worktree row have no worktree to scope an ordinal to. */
export function unassignedLabel(session: SessionNode): string {
  return `${labelKey(session)} · ${session.tmux_session}`;
}

export function paneTitle(kind: PaneTitleKind, label: string, worktree: string): string {
  if (kind === 'terminal') return `${label} · ${worktree}`;
  return `${kind === 'markdown' ? 'file' : kind} · ${worktree}`;
}

export function gitSummary(worktree: WorktreeNode): { text: string; tone: GitTone } {
  const [text, tone]: [string, GitTone] = worktree.missing
    ? ['checkout missing', 'muted']
    : worktree.dirty
      ? ['uncommitted changes', 'warning']
      : ['clean', 'ok'];
  const counts = [
    worktree.ahead ? `↑${worktree.ahead}` : '',
    worktree.behind ? `↓${worktree.behind}` : '',
  ].filter(Boolean);
  return { text: [text, ...counts].join(' · '), tone };
}

export function findWorktree(
  tree: Tree | null,
  project: string,
  worktree: string,
): WorktreeNode | null {
  return (
    tree?.projects
      .find((candidate) => candidate.name === project)
      ?.worktrees.find((candidate) => candidate.name === worktree) ?? null
  );
}

export function allSessions(tree: Tree | null): SessionNode[] {
  if (!tree) return [];
  return tree.projects
    .flatMap((project) => project.worktrees)
    .flatMap((worktree) => worktree.sessions)
    .concat(tree.unassigned_sessions);
}

export function findSession(tree: Tree | null, id: string): SessionNode | null {
  return allSessions(tree).find((session) => session.id === id) ?? null;
}
