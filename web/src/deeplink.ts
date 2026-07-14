const CHAT_PATH = /^\/chat\/([^/]+)\/?$/;

// The ntfy deep link (task 06) points at /chat/<chat-id>; the SPA reads it on load and opens
// that chat's terminal. Returns null for every non-deep-link path.
export function chatIdFromPath(pathname: string): string | null {
  const id = CHAT_PATH.exec(pathname)?.[1];
  return id ? decodeURIComponent(id) : null;
}
