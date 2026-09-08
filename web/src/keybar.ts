// The phone key bar's byte vocabulary. Every sequence the bar can put on the wire is produced
// here from a closed key union — the bar has no path for arbitrary text.
export type BarKey = 'esc' | 'tab' | 'up' | 'down' | 'left' | 'right';

const ARROW_FINAL = { up: 'A', down: 'B', left: 'D', right: 'C' } as const;

// Ctrl-able characters: the ASCII range whose code point survives the 0x1f mask as a control
// byte. Anything outside it disarms ctrl and is sent as typed.
const CTRL_CHARS = /^[a-zA-Z@[\\\]^_?]$/;

/** The bytes a key-bar tap sends. Arrows follow the terminal's current cursor-key mode. */
export function keySequence(key: BarKey, applicationCursorKeys: boolean): string {
  if (key === 'esc') return '\x1b';
  if (key === 'tab') return '\t';
  return `\x1b${applicationCursorKeys ? 'O' : '['}${ARROW_FINAL[key]}`;
}

/** Applies a pending sticky ctrl to exactly one chunk, armed or not; it never stays armed. */
export function withStickyCtrl(chunk: string, armed: boolean): { data: string; armed: boolean } {
  if (armed && CTRL_CHARS.test(chunk)) {
    return { data: String.fromCharCode(chunk.toUpperCase().charCodeAt(0) & 0x1f), armed: false };
  }
  return { data: chunk, armed: false };
}
