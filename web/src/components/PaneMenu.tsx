import { useState } from 'react';

interface PaneMenuProps {
  title: string;
  onEndSession?: () => void;
  onClose: () => void;
}

// The ⋯ in a pane header. `onEndSession` is absent for panes with no session to end (a dev app is
// stopped from the context bar), which leaves the menu with Close pane alone.
export function PaneMenu({ title, onEndSession, onClose }: PaneMenuProps) {
  const [open, setOpen] = useState(false);
  return (
    <div className="menu-anchor">
      <button
        className="pane-icon"
        aria-label={`Pane menu for ${title}`}
        aria-expanded={open}
        onClick={() => setOpen(!open)}
      >
        <svg width="14" height="14" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
          <circle cx="3.5" cy="8" r="1.4" />
          <circle cx="8" cy="8" r="1.4" />
          <circle cx="12.5" cy="8" r="1.4" />
        </svg>
      </button>
      {open ? (
        <div className="menu" role="menu">
          {onEndSession ? (
            <button
              className="menu-item danger"
              role="menuitem"
              onClick={() => {
                setOpen(false);
                onEndSession();
              }}
            >
              End session
            </button>
          ) : null}
          <button
            className="menu-item"
            role="menuitem"
            onClick={() => {
              setOpen(false);
              onClose();
            }}
          >
            Close pane
          </button>
        </div>
      ) : null}
    </div>
  );
}
