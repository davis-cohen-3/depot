import { useState } from 'react';
import type { ProjectNode, SessionNode, Tree, WorktreeNode } from '../api.ts';
import { formatAge, isStale, sessionLabels, unassignedLabel } from '../tree-model.ts';

interface RailProps {
  tree: Tree | null;
  selected: { project: string; worktree: string } | null;
  openSessions: ReadonlySet<string>;
  offline: boolean;
  /** Render-time clock, passed in so the age labels are a pure function of the tree and a test
      can fix it. No timer: the labels refresh whenever the tree does. */
  now: number;
  selecting: boolean;
  /** `project/worktree` keys ticked for bulk trash. Owned by the shell; the rail only reports. */
  checked: ReadonlySet<string>;
  trashing: boolean;
  onSelectMode: (on: boolean) => void;
  onCheck: (keys: readonly string[], on: boolean) => void;
  onTrashChecked: () => void;
  onSelectWorktree: (project: string, worktree: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenDev: (project: string, worktree: string) => void;
  onNewWorktree: (project: string) => void;
  onAddProject: () => void;
  onReconnect: () => void;
}

function ChevronIcon({ open }: { open: boolean }) {
  return (
    <svg
      width="10"
      height="10"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className={open ? 'rail-chevron open' : 'rail-chevron'}
      aria-hidden="true"
    >
      <path d="M6 3l5 5-5 5" />
    </svg>
  );
}

function PlusIcon({ size }: { size: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.7"
      strokeLinecap="round"
      aria-hidden="true"
    >
      <path d="M8 3v10M3 8h10" />
    </svg>
  );
}

export function Rail({
  tree,
  selected,
  openSessions,
  offline,
  now,
  selecting,
  checked,
  trashing,
  onSelectMode,
  onCheck,
  onTrashChecked,
  onSelectWorktree,
  onOpenSession,
  onOpenDev,
  onNewWorktree,
  onAddProject,
  onReconnect,
}: RailProps) {
  return (
    <aside className="rail">
      <div className="rail-header">
        <span className="rail-brand" />
        <span className="rail-title">Depot</span>
        <span className="spacer" />
        <span className={offline ? 'rail-status offline' : 'rail-status'}>
          <span className="rail-status-dot" />
          {offline ? 'offline' : 'live'}
        </span>
        {offline ? (
          <button className="quiet-button" onClick={onReconnect}>
            Reconnect
          </button>
        ) : null}
        <button
          className={selecting ? 'quiet-button active' : 'quiet-button'}
          aria-label="Select worktrees"
          onClick={() => onSelectMode(!selecting)}
        >
          Select
        </button>
        <button className="quiet-button" aria-label="Add project" onClick={onAddProject}>
          <PlusIcon size={12} />
          Project
        </button>
      </div>
      <nav className="rail-list" aria-label="Projects">
        {tree ? (
          tree.projects.map((project) => (
            <ProjectGroup
              key={project.name}
              project={project}
              selected={selected}
              openSessions={openSessions}
              now={now}
              selecting={selecting}
              checked={checked}
              onCheck={onCheck}
              onSelectWorktree={onSelectWorktree}
              onOpenSession={onOpenSession}
              onOpenDev={onOpenDev}
              onNewWorktree={onNewWorktree}
            />
          ))
        ) : (
          <p className="loading">loading…</p>
        )}
        {tree && tree.unassigned_sessions.length > 0 ? (
          <section className="rail-group">
            <div className="rail-project">
              <span className="rail-project-name">Unassigned</span>
            </div>
            <div className="rail-sessions">
              {tree.unassigned_sessions.map((session) => (
                <SessionRow
                  key={session.id}
                  session={session}
                  label={unassignedLabel(session)}
                  ariaLabel={`Open session ${unassignedLabel(session)}`}
                  open={openSessions.has(session.tmux_session)}
                  onOpen={onOpenSession}
                />
              ))}
            </div>
          </section>
        ) : null}
      </nav>
      {selecting ? (
        <div className="rail-select-footer">
          <span className="rail-select-count">{checked.size} selected</span>
          <span className="spacer" />
          <button
            className="quiet-button danger"
            aria-label={`Trash ${checked.size} worktrees`}
            disabled={checked.size === 0 || trashing}
            onClick={onTrashChecked}
          >
            Trash {checked.size}…
          </button>
          <button className="quiet-button" onClick={() => onSelectMode(false)}>
            Cancel
          </button>
        </div>
      ) : null}
    </aside>
  );
}

function ProjectGroup({
  project,
  selected,
  openSessions,
  now,
  selecting,
  checked,
  onCheck,
  onSelectWorktree,
  onOpenSession,
  onOpenDev,
  onNewWorktree,
}: {
  project: ProjectNode;
  selected: { project: string; worktree: string } | null;
  openSessions: ReadonlySet<string>;
  now: number;
  selecting: boolean;
  checked: ReadonlySet<string>;
  onCheck: (keys: readonly string[], on: boolean) => void;
  onSelectWorktree: (project: string, worktree: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenDev: (project: string, worktree: string) => void;
  onNewWorktree: (project: string) => void;
}) {
  // Deliberately not persisted: a reload returns the rail to its steady state, which is the
  // whole point of grouping the dead ones away.
  const [expanded, setExpanded] = useState(false);
  const isSelected = (worktree: WorktreeNode) =>
    selected?.project === project.name && selected.worktree === worktree.name;
  // Active rows keep tree order — never recency, or rows would jump under a writing agent. The
  // selected worktree stays visible even once it goes stale, so Trash can never act on a row
  // that is folded away.
  const stale = new Set(
    project.worktrees.filter((worktree) => isStale(worktree, now)).map((worktree) => worktree.name),
  );
  const active = project.worktrees.filter(
    (worktree) => !stale.has(worktree.name) || isSelected(worktree),
  );
  const folded = project.worktrees
    .filter((worktree) => stale.has(worktree.name) && !isSelected(worktree))
    .sort((a, b) => a.name.localeCompare(b.name));
  // Select mode opens every group for its duration — the stale rows are the ones you came to
  // clear, and nothing may be trashed that the rail is not showing.
  const open = expanded || selecting;

  const row = (worktree: WorktreeNode) => (
    <WorktreeRow
      key={worktree.name}
      project={project.name}
      worktree={worktree}
      selected={isSelected(worktree)}
      stale={stale.has(worktree.name)}
      openSessions={openSessions}
      now={now}
      selecting={selecting}
      checked={checked.has(`${project.name}/${worktree.name}`)}
      onCheck={onCheck}
      onSelectWorktree={onSelectWorktree}
      onOpenSession={onOpenSession}
      onOpenDev={onOpenDev}
    />
  );

  return (
    <section className="rail-group">
      <div className="rail-project">
        <span className="rail-project-name truncate">{project.name}</span>
        <span className="spacer" />
        <button
          className="rail-new-worktree"
          aria-label={`New worktree in ${project.name}`}
          onClick={() => onNewWorktree(project.name)}
        >
          <PlusIcon size={10} />
          worktree
        </button>
      </div>
      <div className="rail-worktrees">
        {project.worktrees.length === 0 ? <p className="rail-empty">no worktrees</p> : null}
        {active.map(row)}
        {folded.length > 0 ? (
          <div className="rail-stale-divider">
            {/* The count is what the toggle actually reveals, so a selected stale row hoisted
                above is not counted twice. Note this is the toggle's promise only: `select all
                stale` below ticks every stale row in the project, the hoisted one included. */}
            <button
              className="rail-stale-toggle"
              aria-expanded={open}
              aria-label={`Show ${folded.length} stale worktrees in ${project.name}`}
              onClick={() => setExpanded((was) => !was)}
            >
              <ChevronIcon open={open} />
              {folded.length} stale
            </button>
            {selecting ? (
              <>
                <span className="spacer" />
                <button
                  className="rail-stale-select"
                  aria-label={`Select all stale in ${project.name}`}
                  onClick={() =>
                    onCheck(
                      project.worktrees
                        .filter((worktree) => stale.has(worktree.name) && !worktree.missing)
                        .map((worktree) => `${project.name}/${worktree.name}`),
                      true,
                    )
                  }
                >
                  select all
                </button>
              </>
            ) : null}
          </div>
        ) : null}
        {open ? folded.map(row) : null}
      </div>
    </section>
  );
}

function WorktreeRow({
  project,
  worktree,
  selected,
  stale,
  openSessions,
  now,
  selecting,
  checked,
  onCheck,
  onSelectWorktree,
  onOpenSession,
  onOpenDev,
}: {
  project: string;
  worktree: WorktreeNode;
  selected: boolean;
  stale: boolean;
  openSessions: ReadonlySet<string>;
  now: number;
  selecting: boolean;
  checked: boolean;
  onCheck: (keys: readonly string[], on: boolean) => void;
  onSelectWorktree: (project: string, worktree: string) => void;
  onOpenSession: (session: SessionNode, label: string) => void;
  onOpenDev: (project: string, worktree: string) => void;
}) {
  const labels = sessionLabels(worktree.sessions);
  const dev = worktree.dev_app;
  const rowClass = [
    'rail-worktree',
    selected ? 'selected' : '',
    worktree.missing ? 'missing' : '',
    stale ? 'stale' : '',
  ]
    .filter(Boolean)
    .join(' ');
  const age = formatAge(worktree.touched_at, now);
  return (
    <>
      <div className={rowClass}>
        {/* A missing row has no checkout for the route to remove, so it gets no box. Ticking one
            never changes the selection — the box is the only multi-select control. */}
        {selecting && !worktree.missing ? (
          <input
            className="rail-check"
            type="checkbox"
            aria-label={`Select ${worktree.name}`}
            checked={checked}
            onChange={(event) => onCheck([`${project}/${worktree.name}`], event.target.checked)}
          />
        ) : null}
        <button
          className="rail-worktree-select"
          aria-label={`Select worktree ${worktree.name}`}
          onClick={() => onSelectWorktree(project, worktree.name)}
        >
          <span className="rail-worktree-name truncate">{worktree.name}</span>
          {worktree.missing ? (
            <span className="rail-missing">missing</span>
          ) : worktree.branch ? (
            <span className="rail-worktree-branch truncate">{worktree.branch}</span>
          ) : null}
          <span className="spacer" />
          {worktree.dirty ? <span className="rail-dirty-dot" title="uncommitted changes" /> : null}
          {worktree.ahead ? <span className="rail-ahead">↑{worktree.ahead}</span> : null}
          {age ? <span className="rail-age">{age}</span> : null}
        </button>
        {dev && !worktree.missing ? (
          <button
            className={dev.state === 'exited' ? 'rail-dev-badge exited' : 'rail-dev-badge'}
            aria-label={`Open dev app in ${worktree.name}`}
            onClick={() => onOpenDev(project, worktree.name)}
          >
            {dev.port ? `:${dev.port}` : 'dev'}
          </button>
        ) : null}
      </div>
      {worktree.sessions.length > 0 ? (
        <div className="rail-sessions">
          {worktree.sessions.map((session) => {
            const label = labels.get(session.id) ?? session.launcher;
            return (
              <SessionRow
                key={session.id}
                session={session}
                label={label}
                ariaLabel={`Open session ${label} in ${worktree.name}`}
                open={openSessions.has(session.tmux_session)}
                onOpen={onOpenSession}
              />
            );
          })}
        </div>
      ) : null}
    </>
  );
}

function SessionRow({
  session,
  label,
  ariaLabel,
  open,
  onOpen,
}: {
  session: SessionNode;
  label: string;
  ariaLabel: string;
  open: boolean;
  onOpen: (session: SessionNode, label: string) => void;
}) {
  return (
    <button
      className={open ? 'rail-session open' : 'rail-session'}
      data-state={session.state}
      aria-label={ariaLabel}
      onClick={() => onOpen(session, label)}
    >
      <span className="rail-session-dot" data-state={session.state} />
      <span className="truncate">{label}</span>
      <span className="spacer" />
      <span className="rail-session-state">{open ? 'open' : session.state}</span>
    </button>
  );
}
