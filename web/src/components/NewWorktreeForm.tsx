import { useState } from 'react';

interface NewWorktreeFormProps {
  project: string;
  creating: boolean;
  onSubmit: (branch: string, base: string) => void;
  onCancel: () => void;
}

export function NewWorktreeForm({ project, creating, onSubmit, onCancel }: NewWorktreeFormProps) {
  const [branch, setBranch] = useState('');
  const [base, setBase] = useState('');

  return (
    <form
      className="popover"
      aria-label={`New worktree in ${project}`}
      onSubmit={(event) => {
        event.preventDefault();
        if (branch.trim()) onSubmit(branch.trim(), base);
      }}
    >
      <span className="popover-title">New worktree · {project}</span>
      <label className="field">
        branch
        <input
          value={branch}
          placeholder="feat/thing"
          aria-label="branch"
          onChange={(event) => setBranch(event.target.value)}
        />
      </label>
      <label className="field">
        base
        <input
          value={base}
          placeholder="origin/main"
          aria-label="base"
          onChange={(event) => setBase(event.target.value)}
        />
      </label>
      <div className="popover-actions">
        <button className="primary-button" type="submit" disabled={!branch.trim() || creating}>
          {creating ? 'Creating…' : 'Create'}
        </button>
        <button className="quiet-button" type="button" onClick={onCancel}>
          Cancel
        </button>
      </div>
    </form>
  );
}
