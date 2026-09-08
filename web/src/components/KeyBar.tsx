import type { BarKey } from '../keybar.ts';

interface KeyBarProps {
  ctrlArmed: boolean;
  onKey: (key: BarKey) => void;
  onToggleCtrl: () => void;
}

const ARROWS: { key: BarKey; path: string }[] = [
  { key: 'up', path: 'M8 13V3M3 8l5-5 5 5' },
  { key: 'down', path: 'M8 3v10M3 8l5 5 5-5' },
  { key: 'left', path: 'M13 8H3M8 3L3 8l5 5' },
  { key: 'right', path: 'M3 8h10M8 3l5 5-5 5' },
];

function Arrow({ path }: { path: string }) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 16 16"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.8"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
    >
      <path d={path} />
    </svg>
  );
}

// What mobile Safari's keyboard lacks. Every button commits on pointerdown with the default
// prevented, so the soft keyboard never loses focus to the tap and the terminal keeps the caret.
export function KeyBar({ ctrlArmed, onKey, onToggleCtrl }: KeyBarProps) {
  const press = (run: () => void) => (event: React.PointerEvent) => {
    event.preventDefault();
    run();
  };
  return (
    <div className="key-bar" role="group" aria-label="Terminal keys">
      <button className="key-cap" aria-label="esc" onPointerDown={press(() => onKey('esc'))}>
        esc
      </button>
      <button className="key-cap" aria-label="tab" onPointerDown={press(() => onKey('tab'))}>
        tab
      </button>
      <button
        className={ctrlArmed ? 'key-cap pressed' : 'key-cap'}
        aria-label="ctrl"
        aria-pressed={ctrlArmed}
        onPointerDown={press(onToggleCtrl)}
      >
        ctrl
      </button>
      {ARROWS.map((arrow) => (
        <button
          key={arrow.key}
          className="key-cap"
          aria-label={arrow.key}
          onPointerDown={press(() => onKey(arrow.key))}
        >
          <Arrow path={arrow.path} />
        </button>
      ))}
    </div>
  );
}
