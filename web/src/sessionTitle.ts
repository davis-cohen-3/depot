import type { SessionNode } from './api.ts';

export function sessionTitle(session: SessionNode): string {
  return `${session.provider || session.launcher || session.kind} · ${session.tmux_session}`;
}
