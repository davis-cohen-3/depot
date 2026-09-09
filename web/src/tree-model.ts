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

// A month of no commit and no edit. Measured against the live registry the gap sits in the open:
// the freshest abandoned worktree was 37 days old, the stalest live one 26.
export const STALE_AFTER_MS = 30 * 86_400_000;

/** Is this worktree a leftover? A live session at any age says no — an `exited` one is itself a
 * leftover and says nothing. A `missing` row has no checkout to date, so it counts as stale. */
export function isStale(worktree: WorktreeNode, now: number): boolean {
  if (worktree.sessions.some((session) => session.state === 'live')) return false;
  if (!worktree.touched_at) return true;
  return now - Date.parse(worktree.touched_at) >= STALE_AFTER_MS;
}

const HOUR = 3_600_000;
const DAY = 86_400_000;

/** The age on a rail row: coarse enough to read at a glance, exact enough to sort a rail by eye. */
export function formatAge(touchedAt: string | null, now: number): string {
  if (!touchedAt) return '';
  const elapsed = now - Date.parse(touchedAt);
  if (elapsed < HOUR) return 'now';
  if (elapsed < DAY) return `${Math.floor(elapsed / HOUR)}h`;
  const days = Math.floor(elapsed / DAY);
  if (days < 14) return `${days}d`;
  if (days < 56) return `${Math.floor(days / 7)}w`;
  return `${Math.floor(days / 30)}mo`;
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

/** A live session as the empty stage lists it: what to show, and what `onOpenSession` needs. */
export interface LiveWorkRow {
  session: SessionNode;
  label: string;
  title: string;
  meta: string;
}

/** Every live session in the tree, assigned and unassigned alike, newest first. What the stage
 *  shows when nothing is selected: the work actually running, not an instruction to go find it. */
export function liveWork(tree: Tree | null): LiveWorkRow[] {
  if (!tree) return [];
  const rows: LiveWorkRow[] = [];
  for (const project of tree.projects) {
    for (const worktree of project.worktrees) {
      const labels = sessionLabels(worktree.sessions);
      for (const session of worktree.sessions) {
        if (session.state !== 'live') continue;
        const label = labels.get(session.id) ?? session.launcher;
        rows.push({
          session,
          label,
          title: paneTitle('terminal', label, worktree.name),
          meta: project.name,
        });
      }
    }
  }
  for (const session of tree.unassigned_sessions) {
    if (session.state !== 'live') continue;
    // The rail passes the same label for an unassigned row, so both surfaces name it identically.
    const label = unassignedLabel(session);
    rows.push({ session, label, title: label, meta: 'unassigned' });
  }
  return rows.sort((a, b) => byAge(b.session, a.session));
}

const touchedMs = (worktree: WorktreeNode) =>
  worktree.touched_at ? Date.parse(worktree.touched_at) : 0;

/** A worktree as the empty stage lists it, paired with the project it belongs to. */
export interface RecentWorktree {
  project: string;
  worktree: WorktreeNode;
}

/** The worktrees worth going back to: still alive, still checked out, most recently touched
 *  first. Capped, because this is a shortcut into the work and not a second rail. */
export function recentWorktrees(tree: Tree | null, now: number, limit = 5): RecentWorktree[] {
  if (!tree) return [];
  return (
    tree.projects
      .flatMap((project) =>
        project.worktrees
          .filter((worktree) => !worktree.missing && !isStale(worktree, now))
          .map((worktree) => ({ project: project.name, worktree })),
      )
      // Parsed rather than compared lexically: `touched_at` is ISO-8601 UTC but not fixed-width —
      // a whole-second commit time carries no fractional part, an mtime does.
      .sort((a, b) => touchedMs(b.worktree) - touchedMs(a.worktree))
      .slice(0, limit)
  );
}
