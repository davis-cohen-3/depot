import type { Launcher } from '../api.ts';

interface LaunchMenuProps {
  launchers: Launcher[];
  variant: 'menu' | 'buttons';
  disabled?: boolean;
  onLaunch: (launcher: string) => void;
}

function byName(a: Launcher, b: Launcher): number {
  return a.name.localeCompare(b.name);
}

export function LaunchMenu({ launchers, variant, disabled, onLaunch }: LaunchMenuProps) {
  const sorted = [...launchers].sort(byName);
  if (variant === 'buttons') {
    return (
      <div className="launch-buttons">
        {sorted.map((launcher, index) => (
          <button
            key={launcher.name}
            className={index === 0 ? 'primary-button' : 'quiet-button'}
            aria-label={`Launch ${launcher.name}`}
            disabled={disabled}
            onClick={() => onLaunch(launcher.name)}
          >
            {launcher.name}
          </button>
        ))}
      </div>
    );
  }
  return (
    <div className="menu" role="menu" aria-label="Launchers">
      {sorted.map((launcher) => (
        <button
          key={launcher.name}
          className="menu-item"
          role="menuitem"
          aria-label={`Launch ${launcher.name}`}
          disabled={disabled}
          onClick={() => onLaunch(launcher.name)}
        >
          <span>{launcher.name}</span>
          <span className="spacer" />
          <span className="menu-item-meta">
            {launcher.provider ? `${launcher.provider} · ` : ''}
            {launcher.kind}
          </span>
        </button>
      ))}
    </div>
  );
}
