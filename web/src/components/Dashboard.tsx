import type { Tree as TreeData, WorktreeNode } from '../api.ts';

interface DashboardProps {
  tree: TreeData;
  onSelectWorktree: (project: string, worktree: string) => void;
  onAddProject: () => void;
}

function plural(count: number, singular: string, pluralForm = `${singular}s`) {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

function gitLabel(worktree: WorktreeNode) {
  if (worktree.missing) return 'worktree missing';
  const parts = [worktree.dirty ? 'dirty' : 'clean'];
  if (worktree.ahead) parts.push(`${worktree.ahead} ahead`);
  if (worktree.behind) parts.push(`${worktree.behind} behind`);
  return parts.join(' · ');
}

export function Dashboard({ tree, onSelectWorktree, onAddProject }: DashboardProps) {
  const worktrees = tree.projects.flatMap((project) => project.worktrees);
  const liveSessions = worktrees
    .flatMap((worktree) => worktree.sessions)
    .filter((session) => session.state === 'live');
  const summary = [
    plural(tree.projects.length, 'project'),
    plural(worktrees.length, 'worktree'),
    plural(liveSessions.length, 'live session'),
  ].join(' · ');

  return (
    <main className="dashboard">
      <header className="dashboard-hero">
        <div>
          <span className="eyebrow">Operational overview</span>
          <h2>Projects &amp; worktrees</h2>
          <p className="dashboard-summary">{summary}</p>
        </div>
        <button className="primary-button" onClick={onAddProject}>
          Register project
        </button>
      </header>
      <p className="launch-policy">
        Processes start only when you explicitly launch a session or dev app.
      </p>
      <div className="dashboard-projects">
        {tree.projects.map((project) => (
          <section className="dashboard-project" key={project.name}>
            <header>
              <div>
                <h3>{project.name}</h3>
                <span>{project.repo}</span>
              </div>
              <span>{plural(project.worktrees.length, 'worktree')}</span>
            </header>
            <div className="dashboard-worktrees">
              {project.worktrees.map((worktree) => {
                const live = worktree.sessions.filter((session) => session.state === 'live');
                return (
                  <button
                    className="dashboard-worktree"
                    key={worktree.name}
                    aria-label={`View ${project.name}/${worktree.name} worktree`}
                    onClick={() => onSelectWorktree(project.name, worktree.name)}
                  >
                    <span className="dashboard-worktree-identity">
                      <span className={`workspace-swatch${worktree.missing ? ' warning' : ''}`} />
                      <span>
                        <strong>{worktree.name}</strong>
                        <small>{worktree.branch ?? 'branch unavailable'}</small>
                      </span>
                    </span>
                    <span className="dashboard-worktree-sessions">
                      {live.length > 0 ? (
                        live.map((session) => (
                          <span className="chat-chip" key={session.id}>
                            <span className="state-dot" data-state={session.state} />
                            {session.launcher || session.kind}
                          </span>
                        ))
                      ) : (
                        <small>no live sessions</small>
                      )}
                    </span>
                    <span className="dashboard-worktree-git">
                      <small>{gitLabel(worktree)}</small>
                      {worktree.dev_app ? <small>dev {worktree.dev_app.state}</small> : null}
                    </span>
                    <span className="row-arrow">›</span>
                  </button>
                );
              })}
            </div>
          </section>
        ))}
      </div>
    </main>
  );
}
