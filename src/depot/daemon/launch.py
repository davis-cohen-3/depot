"""Launch opaque configured commands in persistent, tagged tmux sessions."""

from __future__ import annotations

import uuid
from pathlib import Path

from depot.config import LaunchPreset
from depot.daemon import tmux
from depot.daemon.store import Session, Store


def launch_session(
    store: Store,
    socket: str,
    *,
    project: str,
    worktree: str,
    worktree_path: str,
    depot_env: str,
    launcher: LaunchPreset,
    now: str,
) -> tuple[Session | None, str]:
    """Start the configured command verbatim and persist only operational session metadata."""
    if "\x00" in launcher.launch:
        return None, "launcher command contains a null byte"
    if not Path(worktree_path).is_dir():
        return None, f"worktree path {worktree_path!r} is not a directory"
    command = launcher.launch.strip()
    if not command:
        return None, f"launcher {launcher.name!r} renders an empty launch command"

    session_id = str(uuid.uuid4())
    tmux_session = f"session-{session_id.replace('-', '')[:12]}"
    ok, error = tmux.new_session(
        socket,
        tmux_session,
        cwd=worktree_path,
        command=command,
        env_vars={
            "DEPOT_ENV": depot_env,
            "DEPOT_PROJECT": project,
            "DEPOT_WORKTREE": worktree,
            "DEPOT_SESSION_ID": session_id,
        },
    )
    if not ok:
        return None, error or "tmux new-session failed"
    # Belt to the global remain-on-exit brace: a session that is already gone must never be
    # tagged and persisted, or the row lingers as an unexplained `missing` node in the tree.
    if not tmux.has_session(socket, tmux_session):
        return None, f"launcher {launcher.name!r} exited before it could be tagged"
    tmux.set_session_option(socket, tmux_session, tmux.SESSION_TAG, session_id)
    tmux.set_session_option(socket, tmux_session, tmux.KIND_TAG, launcher.kind)
    tmux.set_session_option(socket, tmux_session, "remain-on-exit", "on")
    session = Session(
        id=session_id,
        project=project,
        worktree=worktree,
        tmux_session=tmux_session,
        launcher=launcher.name,
        provider=launcher.provider,
        kind=launcher.kind,
        created_at=now,
        closed_at=None,
        last_seen_at=now,
    )
    try:
        store.add_session(session)
    except Exception as error:  # keep a failed DB write from orphaning a live process
        tmux.kill_session(socket, tmux_session)
        return None, str(error)
    return session, ""
