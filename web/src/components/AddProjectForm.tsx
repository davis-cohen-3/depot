import { useState } from 'react';
import type { AddProjectInput } from '../api.ts';

interface AddProjectFormProps {
  onSubmit: (input: AddProjectInput) => void;
  onCancel: () => void;
}

export function AddProjectForm({ onSubmit, onCancel }: AddProjectFormProps) {
  const [sourceKind, setSourceKind] = useState<'local' | 'github'>('local');
  const [name, setName] = useState('');
  const [path, setPath] = useState('');
  const [repository, setRepository] = useState('');
  const [destination, setDestination] = useState('');
  const [worktreeRoot, setWorktreeRoot] = useState('');
  const [setupCommand, setSetupCommand] = useState('');
  const [devCommand, setDevCommand] = useState('');

  const submit = () => {
    const input: AddProjectInput = {
      name: name.trim(),
      source:
        sourceKind === 'local'
          ? { kind: 'local', path: path.trim() }
          : {
              kind: 'github',
              repository: repository.trim(),
              destination: destination.trim(),
            },
      single_instance: true,
    };
    if (worktreeRoot.trim()) input.worktree_root = worktreeRoot.trim();
    if (setupCommand.trim()) input.setup_cmd = setupCommand.trim();
    if (devCommand.trim()) input.dev_cmd = devCommand.trim();
    onSubmit(input);
  };

  return (
    <section className="project-sheet" aria-label="Add project">
      <div className="sheet-heading">
        <div>
          <span className="eyebrow">Project registry</span>
          <h2>{sourceKind === 'local' ? 'Add a local repository' : 'Clone a GitHub repository'}</h2>
        </div>
        <button className="quiet-button" onClick={onCancel} aria-label="Close add project">
          Close
        </button>
      </div>
      <div className="source-switch" aria-label="Project source">
        <button
          className={sourceKind === 'local' ? 'active' : ''}
          onClick={() => setSourceKind('local')}
        >
          Use local repository
        </button>
        <button
          className={sourceKind === 'github' ? 'active' : ''}
          onClick={() => setSourceKind('github')}
        >
          Clone from GitHub
        </button>
      </div>
      <div className="project-form-grid">
        <label>
          project name
          <input value={name} onChange={(event) => setName(event.target.value)} />
        </label>
        {sourceKind === 'local' ? (
          <label>
            local repository
            <input
              value={path}
              placeholder="/Users/you/code/project"
              onChange={(event) => setPath(event.target.value)}
            />
          </label>
        ) : (
          <>
            <label>
              GitHub repository
              <input
                value={repository}
                placeholder="owner/repository"
                onChange={(event) => setRepository(event.target.value)}
              />
            </label>
            <label>
              clone destination
              <input
                value={destination}
                placeholder="/Users/you/code/project"
                onChange={(event) => setDestination(event.target.value)}
              />
            </label>
          </>
        )}
        <label>
          worktree root
          <input
            value={worktreeRoot}
            placeholder="optional · ~/workspaces/project"
            onChange={(event) => setWorktreeRoot(event.target.value)}
          />
        </label>
        <label>
          setup command
          <input
            value={setupCommand}
            placeholder="optional · make setup"
            onChange={(event) => setSetupCommand(event.target.value)}
          />
        </label>
        <label>
          dev command
          <input
            value={devCommand}
            placeholder="optional · npm run dev"
            onChange={(event) => setDevCommand(event.target.value)}
          />
        </label>
      </div>
      <div className="sheet-actions">
        <button
          className="primary-button"
          onClick={submit}
          disabled={
            !name.trim() ||
            (sourceKind === 'local' ? !path.trim() : !repository.trim() || !destination.trim())
          }
        >
          {sourceKind === 'local' ? 'Add local project' : 'Clone and add project'}
        </button>
        <span>Depot registers the repository; it does not start an agent.</span>
      </div>
    </section>
  );
}
