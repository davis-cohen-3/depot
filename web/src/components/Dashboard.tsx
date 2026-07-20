import type { Tree as TreeData, WorkspaceNode } from '../api.ts';

interface DashboardProps {
  tree: TreeData;
  onSelectWorkspace: (project: string, workspace: string, memoryInitialized: boolean) => void;
  onAddProject: () => void;
}

function plural(count: number, singular: string, pluralForm = `${singular}s`) {
  return `${count} ${count === 1 ? singular : pluralForm}`;
}

function setupLabel(workspace: WorkspaceNode) {
  if (!workspace.setup) return 'setup not reported';
  return `setup ${workspace.setup.status}`;
}

function gitLabel(workspace: WorkspaceNode) {
  if (workspace.missing) return 'worktree missing';
  const parts = [workspace.dirty ? 'dirty' : 'clean'];
  if (workspace.ahead) parts.push(`${workspace.ahead} ahead`);
  if (workspace.behind) parts.push(`${workspace.behind} behind`);
  return parts.join(' · ');
}

export function Dashboard({ tree, onSelectWorkspace, onAddProject }: DashboardProps) {
  const workspaces = tree.projects.flatMap((project) => project.workspaces);
  const liveChats = workspaces.flatMap((workspace) => workspace.chats).filter((chat) => chat.live);
  const summary = [
    plural(tree.projects.length, 'project'),
    plural(workspaces.length, 'workspace'),
    plural(liveChats.length, 'live chat'),
  ].join(' · ');
  const unavailableProfiles = (tree.profile_statuses ?? []).filter(
    (profile) => profile.agent && !profile.available,
  );

  return (
    <main className="dashboard">
      <header className="dashboard-hero">
        <div>
          <span className="eyebrow">Operational overview</span>
          <h2>Projects &amp; workspaces</h2>
          <p className="dashboard-summary">{summary}</p>
        </div>
        <button className="primary-button" onClick={onAddProject}>
          Register project
        </button>
      </header>

      {unavailableProfiles.length > 0 ? (
        <section className="attention-strip" aria-label="Provider attention">
          <span className="eyebrow">Needs attention</span>
          <div>
            {unavailableProfiles.map((profile) => (
              <span className="attention-chip" key={profile.name}>
                <span className="status-light warning" />
                {profile.name}: {profile.error ?? 'unavailable'}
              </span>
            ))}
          </div>
        </section>
      ) : null}

      <p className="launch-policy">Agent processes start only when you explicitly launch a chat.</p>

      <div className="dashboard-projects">
        {tree.projects.map((project) => (
          <section className="dashboard-project" key={project.name}>
            <header>
              <div>
                <h3>{project.name}</h3>
                <span>{project.repo}</span>
              </div>
              <span>{plural(project.workspaces.length, 'workspace')}</span>
            </header>
            <div className="dashboard-workspaces">
              {project.workspaces.map((workspace) => {
                const live = workspace.chats.filter((chat) => chat.live);
                return (
                  <button
                    className="dashboard-workspace"
                    key={workspace.name}
                    aria-label={`View ${project.name}/${workspace.name} workspace`}
                    onClick={() =>
                      onSelectWorkspace(
                        project.name,
                        workspace.name,
                        workspace.memory_initialized ?? false,
                      )
                    }
                  >
                    <span className="dashboard-workspace-identity">
                      <span className={`workspace-swatch${workspace.missing ? ' warning' : ''}`} />
                      <span>
                        <strong>{workspace.name}</strong>
                        <small>{workspace.branch ?? 'branch unavailable'}</small>
                      </span>
                    </span>
                    <span className="dashboard-workspace-chats">
                      {live.length > 0 ? (
                        live.map((chat) => (
                          <span className="chat-chip" key={chat.id}>
                            <span className="state-dot" data-state={chat.state} />
                            {chat.profile || 'shell'}
                          </span>
                        ))
                      ) : (
                        <small>no live chats</small>
                      )}
                    </span>
                    <span className="dashboard-workspace-health">
                      <small className={workspace.memory_initialized ? 'ready' : 'warning'}>
                        {workspace.memory_initialized ? 'memory ready' : 'memory not initialized'}
                      </small>
                      <small>{setupLabel(workspace)}</small>
                    </span>
                    <span className="dashboard-workspace-git">
                      <small>{gitLabel(workspace)}</small>
                      {workspace.archived ? <small>archived</small> : null}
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
