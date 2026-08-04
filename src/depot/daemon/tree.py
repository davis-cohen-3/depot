"""Live operational tree projection for the daemon and web shell."""

from __future__ import annotations

from dataclasses import asdict
from datetime import datetime, timezone

from depot.config import LaunchPreset, Project
from depot.daemon import dev_servers, tmux
from depot.daemon.store import Session, Store
from depot import worktrees


def _session_projection_for_socket(
    session: Session, socket: str, tags: dict[str, tmux.SessionTags]
) -> dict[str, object]:
    session_name = next(
        (
            name
            for name, tag in tags.items()
            if tag.session_id == session.id or tag.legacy_id == session.id
        ),
        None,
    )
    if session_name is None:
        return {**asdict(session), "live": False, "state": "missing"}
    pane = tmux.pane_state(socket, session_name)
    return {
        **asdict(session),
        "tmux_session": session_name,
        "live": True,
        "state": "exited" if pane is not None and pane.dead else "live",
    }


def _ephemeral_session(
    session_id: str, session_name: str, kind: str, now: str
) -> dict[str, object]:
    return {
        "id": session_id,
        "project": "",
        "worktree": "",
        "tmux_session": session_name,
        "launcher": "",
        "provider": None,
        "kind": kind,
        "created_at": now,
        "closed_at": None,
        "last_seen_at": now,
        "live": True,
        "state": "live",
    }


def _dev_projection(
    socket: str, project: Project, worktree: str, session_names: set[str]
) -> dict[str, object] | None:
    status = dev_servers.dev_server_status(socket, project.name, worktree, session_names)
    if status is None:
        return None
    return {
        **status,
        "state": {"running": "live", "crashed": "exited"}.get(
            str(status.get("state")), str(status.get("state"))
        ),
    }


def build_tree(
    store: Store,
    socket: str,
    projects: list[Project],
    launchers: dict[str, LaunchPreset],
) -> dict[str, object]:
    now = datetime.now(timezone.utc).isoformat()
    tags = tmux.session_tags(socket)
    session_names = set(tags)
    sessions = store.open_sessions()
    known_ids = {session.id for session in sessions}
    projected_sessions = {
        session.id: _session_projection_for_socket(session, socket, tags) for session in sessions
    }
    unassigned: list[dict[str, object]] = []
    represented_unassigned: set[str] = set()
    for session in sessions:
        if not session.project or not session.worktree:
            unassigned.append(projected_sessions[session.id])
            represented_unassigned.add(session.id)
    for name, tag in tags.items():
        if tag.session_id is None or tag.kind not in {"agent", "terminal"}:
            continue
        if tag.session_id not in known_ids:
            unassigned.append(_ephemeral_session(tag.session_id, name, tag.kind, now))
        elif tag.session_id not in represented_unassigned:
            # A known operational session with no project/worktree is already persisted but must
            # remain visible outside the configured project tree.
            session = next((item for item in sessions if item.id == tag.session_id), None)
            if session is not None and (not session.project or not session.worktree):
                unassigned.append(projected_sessions[session.id])
                represented_unassigned.add(session.id)

    project_nodes: list[dict[str, object]] = []
    for project in projects:
        discovered = worktrees.discover(project)
        worktree_nodes: list[dict[str, object]] = []
        represented: set[str] = set()
        for worktree in discovered:
            represented.add(worktree.name)
            attached = [
                projected_sessions[session.id]
                for session in sessions
                if session.id in projected_sessions
                and session.project == project.name
                and session.worktree == worktree.name
            ]
            worktree_nodes.append(
                {
                    "name": worktree.name,
                    "path": str(worktree.path),
                    "branch": worktree.branch,
                    "dirty": worktree.dirty,
                    "ahead": worktree.ahead,
                    "behind": worktree.behind,
                    "missing": False,
                    "sessions": attached,
                    "dev_app": _dev_projection(socket, project, worktree.name, session_names),
                }
            )
        missing_names = sorted(
            {
                session.worktree
                for session in sessions
                if session.project == project.name and session.worktree not in represented
            }
        )
        for missing_name in missing_names:
            represented.add(missing_name)
            worktree_nodes.append(
                {
                    "name": missing_name,
                    "path": None,
                    "branch": None,
                    "dirty": None,
                    "ahead": None,
                    "behind": None,
                    "missing": True,
                    "sessions": [
                        projected_sessions[session.id]
                        for session in sessions
                        if session.project == project.name and session.worktree == missing_name
                    ],
                    "dev_app": None,
                }
            )
        project_nodes.append(
            {
                "name": project.name,
                "repo": str(project.repo),
                "dev": bool(project.dev_cmd),
                "worktrees": worktree_nodes,
            }
        )

    return {
        "projects": project_nodes,
        "unassigned_sessions": unassigned,
        "launchers": [asdict(launchers[name]) for name in sorted(launchers)],
    }
