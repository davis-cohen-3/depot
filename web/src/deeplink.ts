const SESSION_PATH = /^\/session\/([^/]+)\/?$/;

// Route parsing is intentionally separate from session liveness. The SPA can use this value to
// focus a tagged tmux session, while the daemon remains the authority on whether it is attachable.
export function sessionIdFromPath(pathname: string): string | null {
  const id = SESSION_PATH.exec(pathname)?.[1];
  return id ? decodeURIComponent(id) : null;
}
