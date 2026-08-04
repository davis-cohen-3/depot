import { useState } from 'react';
import type { SessionNode, Tree as TreeData, WorktreeNode } from '../api.ts';
import { LaunchForm } from './LaunchForm.tsx';

interface WorktreeOverviewProps {
  project: string;
  worktree: WorktreeNode;
  tree: TreeData;
  openSessions: ReadonlySet<string>;
  loading: boolean;
  onOpenSession: (session: string, title: string) => void;
  onLaunch: (launcher: string) => void;
  onStartDev: () => void;
  onStopDev: () => void;
  onTrash: () => void;
  onOpenDiff: () => void;
  onOpenMarkdown: () => void;
}

function sessionTitle(session: SessionNode) {
  return `${session.provider ?? session.launcher ?? session.kind} · ${session.tmux_session}`;
}

export function WorktreeOverview({
  project,
  worktree,
  tree,
  openSessions,
  loading,
  onOpenSession,
  onLaunch,
  onStartDev,
  onStopDev,
  onTrash,
  onOpenDiff,
  onOpenMarkdown,
}: WorktreeOverviewProps) {
  const [launching, setLaunching] = useState(false);
  if (loading) return <main className="workspace-overview loading">Loading worktree…</main>;

  return (
    <main className="workspace-overview">
      <header className="workspace-hero">
        <div>
          <span className="eyebrow">
            {project} / {worktree.name}
          </span>
          <h2>{worktree.branch ?? 'Worktree unavailable'}</h2>
          <p>
            {worktree.missing
              ? 'The Git checkout is missing; existing session metadata remains visible.'
              : `${worktree.dirty ? 'Dirty' : 'Clean'} Git worktree`}
          </p>
        </div>
        <div className="readiness-stack">
          <span className={worktree.dirty ? 'status-warning' : 'status-ready'}>
            {worktree.dirty ? 'changes present' : 'clean'}
          </span>
          <button
            className="primary-button"
            onClick={() => setLaunching(true)}
            disabled={worktree.missing}
          >
            Launch session
          </button>
        </div>
      </header>

      {launching ? (
        <LaunchForm
          launchers={tree.launchers}
          onSubmit={(launcher) => {
            setLaunching(false);
            onLaunch(launcher);
          }}
          onCancel={() => setLaunching(false)}
        />
      ) : null}

      <section className="workspace-sessions" aria-labelledby="worktree-sessions-heading">
        <div className="workspace-sessions-heading">
          <div>
            <span className="eyebrow">Persistent tmux processes</span>
            <h3 id="worktree-sessions-heading">Sessions</h3>
          </div>
          <div className="sheet-actions">
            <button className="quiet-button" onClick={onOpenDiff} disabled={worktree.missing}>
              Git diff
            </button>
            <button className="quiet-button" onClick={onOpenMarkdown} disabled={worktree.missing}>
              Open file
            </button>
          </div>
        </div>
        {worktree.sessions.length > 0 ? (
          <div className="workspace-chat-list">
            {worktree.sessions.map((session) => {
              const open = openSessions.has(session.tmux_session);
              return (
                <button
                  key={session.id}
                  className={`workspace-chat${open ? ' open' : ''}${session.state === 'missing' ? ' dead' : ''}`}
                  aria-label={`Open ${session.kind} session ${session.tmux_session}`}
                  onClick={() => onOpenSession(session.tmux_session, sessionTitle(session))}
                >
                  <span className="state-dot" data-state={session.state} />
                  <span className="workspace-chat-identity">
                    <strong>{session.launcher || session.kind}</strong>
                    <span>{session.tmux_session}</span>
                  </span>
                  <span className="workspace-chat-state">{open ? 'open' : session.state}</span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="workspace-empty-state">No sessions yet. Launch one when you are ready.</p>
        )}
      </section>

      <section className="workspace-ledger">
        <article>
          <span className="eyebrow">Git state</span>
          <p>
            {worktree.dirty ? 'uncommitted changes' : 'clean'}
            {worktree.ahead ? ` · ${worktree.ahead} ahead` : ''}
            {worktree.behind ? ` · ${worktree.behind} behind` : ''}
          </p>
        </article>
        <article>
          <span className="eyebrow">Dev app</span>
          {worktree.dev_app ? (
            <div className="sheet-actions">
              <p>
                {worktree.dev_app.state}
                {worktree.dev_app.port ? ` · :${worktree.dev_app.port}` : ''}
              </p>
              <button className="quiet-button" onClick={onStopDev}>
                stop
              </button>
            </div>
          ) : (
            <button className="quiet-button" onClick={onStartDev}>
              start
            </button>
          )}
        </article>
        <article>
          <span className="eyebrow">Worktree actions</span>
          <button className="quiet-button" onClick={onTrash} disabled={worktree.missing}>
            Confirmed trash
          </button>
        </article>
      </section>
    </main>
  );
}
