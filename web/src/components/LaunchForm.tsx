import { useState } from 'react';
import type { ProfileStatus } from '../api.ts';

interface LaunchFormProps {
  profiles: string[];
  profileStatuses?: ProfileStatus[];
  onSubmit: (profile: string, prompt: string) => void;
  onCancel: () => void;
}

export function LaunchForm({ profiles, profileStatuses, onSubmit, onCancel }: LaunchFormProps) {
  const options = profiles.map((name) => ({
    name,
    status: profileStatuses?.find((candidate) => candidate.name === name),
  }));
  const [profile, setProfile] = useState(
    options.find(({ status }) => status?.available !== false)?.name ?? '',
  );
  const [prompt, setPrompt] = useState('');
  const selectedStatus = options.find((option) => option.name === profile)?.status;
  const unavailable = options.filter(({ status }) => status?.available === false);

  return (
    <div className="launch-form">
      <label>
        profile
        <select value={profile} onChange={(event) => setProfile(event.target.value)}>
          {options.map(({ name, status }) => (
            <option key={name} value={name} disabled={status?.available === false}>
              {profileStatuses
                ? `${name} · ${status?.available === false ? 'unavailable' : 'ready'}`
                : name}
            </option>
          ))}
        </select>
      </label>
      {unavailable.length > 0 ? (
        <div className="profile-readiness" role="status">
          {unavailable.map(({ name, status }) => (
            <p key={name}>
              <strong>{name}</strong>: {status?.error ?? 'Provider is unavailable'}
            </p>
          ))}
        </div>
      ) : null}
      <label>
        prompt
        <textarea
          value={prompt}
          placeholder="optional initial prompt"
          onChange={(event) => setPrompt(event.target.value)}
        />
      </label>
      <div className="launch-actions">
        <button
          onClick={() => onSubmit(profile, prompt)}
          disabled={!profile || selectedStatus?.available === false}
        >
          launch
        </button>
        <button onClick={onCancel}>cancel</button>
      </div>
    </div>
  );
}
