import { useState } from 'react';
import type { Launcher } from '../api.ts';

interface LaunchFormProps {
  launchers: Launcher[];
  onSubmit: (launcher: string) => void;
  onCancel: () => void;
}

export function LaunchForm({ launchers, onSubmit, onCancel }: LaunchFormProps) {
  const [launcher, setLauncher] = useState(launchers[0]?.name ?? '');
  const selected = launchers.find((candidate) => candidate.name === launcher);

  return (
    <div className="launch-form">
      <label>
        launcher
        <select value={launcher} onChange={(event) => setLauncher(event.target.value)}>
          {launchers.map((candidate) => (
            <option key={candidate.name} value={candidate.name}>
              {candidate.name}
              {candidate.provider ? ` · ${candidate.provider}` : ''} · {candidate.kind}
            </option>
          ))}
        </select>
      </label>
      {selected ? (
        <p className="launch-note">
          Depot starts the configured {selected.kind} process and opens its terminal. Type the first
          instruction there.
        </p>
      ) : null}
      <div className="launch-actions">
        <button onClick={() => onSubmit(launcher)} disabled={!launcher}>
          launch
        </button>
        <button onClick={onCancel}>cancel</button>
      </div>
    </div>
  );
}
