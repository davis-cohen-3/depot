"""Dev servers as tmux sessions: reserved-name, @depot_dev-tagged, DEPOT_PORT in the env.

Pure tmux state (no SQLite) — a dev server survives daemon restarts for free and its pane
re-attaches through the same bridge as chats (`_viewable` already accepts @depot_dev). One dev
session per (project, workspace), named by `tmux.dev_session_name`. `remain-on-exit on` keeps a
crashed server's dead pane inspectable.
"""

from __future__ import annotations

from typing import Collection

from depot.config import Project
from depot.daemon import tmux

DEPOT_PORT = "DEPOT_PORT"


def project_dev_workspaces(socket: str, project: str) -> list[str]:
    """Workspace names occupying a dev-session reserved name for this project (incl. crashed).

    Fail-safe like `dev_session_live`: matches the reserved namespace by name, NOT by tag, so an
    untagged collision still counts as "occupied" and blocks a second single_instance start. The
    `--` delimiter disambiguates projects for every real registry name (project names don't embed
    `--`); a project that is a literal prefix of another would be the one ambiguous case.
    """
    prefix = f"dev-{project}--"
    return sorted(
        name[len(prefix) :] for name in tmux.list_sessions(socket) if name.startswith(prefix)
    )


def all_dev_ports(socket: str) -> set[int]:
    """DEPOT_PORT of every live dev session — ports already handed out (PR #5's `taken` set)."""
    ports: set[int] = set()
    for name in tmux.list_sessions(socket):
        if not name.startswith("dev-"):
            continue
        value = tmux.session_env_var(socket, name, DEPOT_PORT)
        if value and value.isdigit():
            ports.add(int(value))
    return ports


def start_dev_server(
    socket: str, *, project: Project, workspace: str, workspace_path: str, port: int
) -> tuple[bool, str]:
    """Create the reserved dev session running dev_cmd; returns (ok, session_name | error)."""
    session = tmux.dev_session_name(project.name, workspace)
    ok, error = tmux.new_chat_session(
        socket,
        session,
        cwd=workspace_path,
        command=project.dev_cmd or "",
        env_vars={
            "DEPOT_ROOT_PATH": str(project.repo),
            "DEPOT_WORKSPACE_NAME": workspace,
            DEPOT_PORT: str(port),
        },
    )
    if not ok:
        return False, error or "tmux new-session failed"
    tmux.set_session_option(socket, session, tmux.DEV_TAG, f"{project.name}--{workspace}")
    tmux.set_session_option(socket, session, "remain-on-exit", "on")
    return True, session


def dev_server_status(
    socket: str, project: str, workspace: str, session_names: Collection[str]
) -> dict[str, object] | None:
    """A workspace's dev server for the tree, or None when there is none we can attach to."""
    session = tmux.dev_session_name(project, workspace)
    if session not in session_names:
        return None
    if tmux.get_session_option(socket, session, tmux.DEV_TAG) is None:
        return None  # untagged collision: the bridge would refuse it, so don't advertise it
    state = tmux.pane_state(socket, session)
    value = tmux.session_env_var(socket, session, DEPOT_PORT)
    return {
        "session": session,
        "state": "crashed" if (state and state.dead) else "running",
        "port": int(value) if value and value.isdigit() else None,
    }
