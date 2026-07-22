import { useState } from 'react';
import type {
  ChatNode,
  ProfileStatus,
  WorkspaceCheckpointInput,
  WorkspaceMemoryProjection,
  WorkspaceSetupProjection,
} from '../api.ts';
import { LaunchForm } from './LaunchForm.tsx';

interface WorkspaceOverviewProps {
  project: string;
  workspace: string;
  memory: WorkspaceMemoryProjection | null;
  setup: WorkspaceSetupProjection | null;
  memoryInitialized: boolean;
  loading: boolean;
  chats: ChatNode[];
  profiles: string[];
  profileStatuses?: ProfileStatus[];
  openSessions: ReadonlySet<string>;
  onOpenChat: (session: string, title: string) => void;
  onLaunch: (profile: string, prompt: string) => void;
  onCheckpoint: (input: WorkspaceCheckpointInput) => void;
  onRetrySetup: () => void;
  onInitialize: (title: string, objective: string) => void;
}

export function WorkspaceOverview({
  project,
  workspace,
  memory,
  setup,
  memoryInitialized,
  loading,
  chats,
  profiles,
  profileStatuses,
  openSessions,
  onOpenChat,
  onLaunch,
  onCheckpoint,
  onRetrySetup,
  onInitialize,
}: WorkspaceOverviewProps) {
  const [checkpointing, setCheckpointing] = useState(false);
  const [progress, setProgress] = useState('');
  const [currentPosition, setCurrentPosition] = useState('');
  const [nextMilestone, setNextMilestone] = useState('');
  const [memoryTitle, setMemoryTitle] = useState('');
  const [memoryObjective, setMemoryObjective] = useState('');
  const [launching, setLaunching] = useState(false);
  if (loading) return <main className="workspace-overview loading">Loading workspace…</main>;
  if (!memoryInitialized) {
    return (
      <main className="workspace-overview initialize-memory">
        <header className="workspace-hero">
          <div>
            <span className="eyebrow">
              {project} / {workspace}
            </span>
            <h2>Initialize workspace memory</h2>
            <p>Give this existing worktree a durable identity and a concise purpose.</p>
          </div>
        </header>
        <section className="checkpoint-form">
          <label>
            workspace memory title
            <input value={memoryTitle} onChange={(event) => setMemoryTitle(event.target.value)} />
          </label>
          <label>
            workspace objective
            <textarea
              value={memoryObjective}
              onChange={(event) => setMemoryObjective(event.target.value)}
            />
          </label>
          <button
            className="primary-button"
            disabled={!memoryTitle.trim() || !memoryObjective.trim()}
            onClick={() => onInitialize(memoryTitle.trim(), memoryObjective.trim())}
          >
            Initialize workspace memory
          </button>
        </section>
      </main>
    );
  }
  if (!memory)
    return <main className="workspace-overview empty">Workspace memory unavailable.</main>;

  const orientation = memory.map;
  const setupLabel = !setup?.configured
    ? 'setup not configured'
    : setup.run
      ? `setup ${setup.run.status}`
      : 'setup not run';

  return (
    <main className="workspace-overview">
      <header className="workspace-hero">
        <div>
          <span className="eyebrow">
            {project} / {workspace}
          </span>
          <h2>{orientation.title}</h2>
          <p>{orientation.objective}</p>
        </div>
        <div className="readiness-stack">
          <span className={memory.validation.valid ? 'status-ready' : 'status-warning'}>
            {memory.validation.valid ? 'memory valid' : 'memory needs attention'}
          </span>
          <span className={`setup-status ${setup?.run?.status ?? 'not-run'}`}>{setupLabel}</span>
          {setup?.run?.status === 'failed' ? (
            <button className="quiet-button" onClick={onRetrySetup}>
              Retry setup
            </button>
          ) : null}
          <button className="primary-button" onClick={() => setCheckpointing(true)}>
            Write checkpoint
          </button>
        </div>
      </header>

      <section className="workspace-sessions" aria-labelledby="workspace-chats-heading">
        <div className="workspace-sessions-heading">
          <div>
            <span className="eyebrow">Native sessions</span>
            <h3 id="workspace-chats-heading">Chats</h3>
          </div>
          <button
            className="primary-button"
            aria-label={`Start new chat in ${workspace}`}
            onClick={() => setLaunching(true)}
          >
            New chat
          </button>
        </div>

        {launching ? (
          <LaunchForm
            profiles={profiles}
            profileStatuses={profileStatuses}
            onSubmit={(profile, prompt) => {
              setLaunching(false);
              onLaunch(profile, prompt);
            }}
            onCancel={() => setLaunching(false)}
          />
        ) : null}

        {chats.length > 0 ? (
          <div className="workspace-chat-list">
            {chats.map((chat) => {
              const provider = chat.profile || 'shell';
              const open = openSessions.has(chat.tmux_session);
              return (
                <button
                  key={chat.id}
                  className={`workspace-chat${open ? ' open' : ''}${chat.live ? '' : ' dead'}`}
                  aria-label={`Open ${provider} chat ${chat.tmux_session}`}
                  onClick={() =>
                    onOpenChat(chat.tmux_session, `${provider} · ${chat.tmux_session}`)
                  }
                >
                  <span className="state-dot" data-state={chat.state} />
                  <span className="workspace-chat-identity">
                    <strong>{provider}</strong>
                    <span>{chat.tmux_session}</span>
                  </span>
                  <span className="workspace-chat-state">
                    {open ? 'open' : chat.live ? chat.state : 'ended'}
                  </span>
                </button>
              );
            })}
          </div>
        ) : (
          <p className="workspace-empty-state">No chats yet. Start one when you are ready.</p>
        )}
      </section>

      {checkpointing ? (
        <section className="checkpoint-form" aria-label="Write checkpoint">
          <label>
            progress
            <textarea value={progress} onChange={(event) => setProgress(event.target.value)} />
          </label>
          <label>
            current position
            <textarea
              value={currentPosition}
              onChange={(event) => setCurrentPosition(event.target.value)}
            />
          </label>
          <label>
            next milestone
            <textarea
              value={nextMilestone}
              onChange={(event) => setNextMilestone(event.target.value)}
            />
          </label>
          <div className="sheet-actions">
            <button
              className="primary-button"
              disabled={!progress.trim()}
              onClick={() => {
                const input: WorkspaceCheckpointInput = {
                  expected_updated_at: orientation.updated_at,
                  progress: progress.trim(),
                };
                if (currentPosition.trim()) input.current_position = currentPosition.trim();
                if (nextMilestone.trim()) input.next_milestone = nextMilestone.trim();
                setCheckpointing(false);
                onCheckpoint(input);
              }}
            >
              Save checkpoint
            </button>
            <button className="quiet-button" onClick={() => setCheckpointing(false)}>
              Cancel
            </button>
          </div>
        </section>
      ) : null}

      <section className="workspace-ledger">
        <article>
          <span className="eyebrow">Current position</span>
          <p>{orientation.current_position || 'No current position recorded.'}</p>
        </article>
        <article>
          <span className="eyebrow">Next milestone</span>
          <p>{orientation.next_milestone || 'No next milestone recorded.'}</p>
        </article>
        <article>
          <span className="eyebrow">Active documents</span>
          {orientation.active_documents.length > 0 ? (
            <ul>
              {orientation.active_documents.map((path) => (
                <li key={path}>{path}</li>
              ))}
            </ul>
          ) : (
            <p>No active documents.</p>
          )}
        </article>
      </section>

      {setup?.log ? (
        <section className="setup-record">
          <div className="setup-record-heading">
            <span className="eyebrow">Setup record</span>
            {setup.truncated ? <span>latest output</span> : null}
          </div>
          <pre>{setup.log}</pre>
        </section>
      ) : null}
    </main>
  );
}
