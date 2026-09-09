"""Live operational tree projection for the daemon and web shell.

The node dataclasses below are the wire contract for ``GET /api/tree``: FastAPI derives the
response schema from them, so the projection is defined here once rather than restated in a
parallel model.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from datetime import datetime, timezone
from typing import Literal

from depot.config import LaunchPreset, Project, SessionKind
from depot.daemon import dev_servers, tmux
from depot.daemon.store import Session, Store
from depot import worktrees

SessionState = Literal["live", "exited", "missing"]
DevAppState = Literal["live", "exited"]


@dataclass(frozen=True)
class SessionNode(Session):
    """A persisted or ephemeral session row plus its liveness against the tmux socket."""

    live: bool
    state: SessionState


@dataclass(frozen=True)
class DevApp:
    session: str
    state: DevAppState
    port: int | None


@dataclass(frozen=True)
class WorktreeNode:
    """``missing`` discriminates: when it is true every git-derived field below is null."""

    name: str
    path: str | None
    branch: str | None
    dirty: bool | None
    ahead: int | None
    behind: int | None
    touched_at: str | None
    missing: bool
    sessions: list[SessionNode]
    dev_app: DevApp | None


@dataclass(frozen=True)
class ProjectNode:
    name: str
    repo: str
    dev: bool
    worktrees: list[WorktreeNode]


@dataclass(frozen=True)
class Tree:
    projects: list[ProjectNode]
    unassigned_sessions: list[SessionNode]
    launchers: list[LaunchPreset]


def _session_projection_for_socket(
    session: Session,
    tags: dict[str, tmux.SessionTags],
    panes: dict[str, tmux.PaneState],
) -> SessionNode:
    session_name = next(
        (
            name
            for name, tag in tags.items()
            if tag.session_id == session.id or tag.legacy_id == session.id
        ),
        None,
    )
    if session_name is None:
        return SessionNode(**asdict(session), live=False, state="missing")
    pane = panes.get(session_name)
    return SessionNode(
        **asdict(replace(session, tmux_session=session_name)),
        live=True,
        state="exited" if pane is not None and pane.dead else "live",
    )


def _ephemeral_session(
    session_id: str, session_name: str, kind: SessionKind, now: str
) -> SessionNode:
    return SessionNode(
        id=session_id,
        project="",
        worktree="",
        tmux_session=session_name,
        launcher="",
        provider=None,
        kind=kind,
        created_at=now,
        closed_at=None,
        last_seen_at=now,
        live=True,
        state="live",
    )


def _dev_projection(
    socket: str,
    project: Project,
    worktree: str,
    tags: dict[str, tmux.SessionTags],
    panes: dict[str, tmux.PaneState],
) -> DevApp | None:
    status = dev_servers.dev_server_status(socket, project.name, worktree, tags, panes)
    if status is None:
        return None
    return DevApp(
        session=status.session,
        state="live" if status.state == "running" else "exited",
        port=status.port,
    )


def build_tree(
    store: Store,
    socket: str,
    projects: list[Project],
    launchers: dict[str, LaunchPreset],
) -> Tree:
    now = datetime.now(timezone.utc).isoformat()
    tags = tmux.session_tags(socket)
    panes = tmux.pane_states(socket)
    sessions = store.open_sessions()
    known_ids = {session.id for session in sessions}
    projected_sessions = {
        session.id: _session_projection_for_socket(session, tags, panes) for session in sessions
    }
    unassigned: list[SessionNode] = []
    represented_unassigned: set[str] = set()
    for session in sessions:
        if not session.project or not session.worktree:
            unassigned.append(projected_sessions[session.id])
            represented_unassigned.add(session.id)
    for name, tag in tags.items():
        if tag.session_id is None or tag.kind is None:
            continue
        if tag.session_id not in known_ids:
            unassigned.append(_ephemeral_session(tag.session_id, name, tag.kind, now))
        elif tag.session_id not in represented_unassigned:
            # A known operational session with no project/worktree is already persisted but must
            # remain visible outside the configured project tree.
            known = next((item for item in sessions if item.id == tag.session_id), None)
            if known is not None and (not known.project or not known.worktree):
                unassigned.append(projected_sessions[known.id])
                represented_unassigned.add(known.id)

    project_nodes: list[ProjectNode] = []
    for project in projects:
        discovered = worktrees.discover(project)
        worktree_nodes: list[WorktreeNode] = []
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
                WorktreeNode(
                    name=worktree.name,
                    path=str(worktree.path),
                    branch=worktree.branch,
                    dirty=worktree.dirty,
                    ahead=worktree.ahead,
                    behind=worktree.behind,
                    touched_at=worktree.touched_at,
                    missing=False,
                    sessions=attached,
                    dev_app=_dev_projection(socket, project, worktree.name, tags, panes),
                )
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
                WorktreeNode(
                    name=missing_name,
                    path=None,
                    branch=None,
                    dirty=None,
                    ahead=None,
                    behind=None,
                    touched_at=None,
                    missing=True,
                    sessions=[
                        projected_sessions[session.id]
                        for session in sessions
                        if session.project == project.name and session.worktree == missing_name
                    ],
                    dev_app=None,
                )
            )
        project_nodes.append(
            ProjectNode(
                name=project.name,
                repo=str(project.repo),
                dev=bool(project.dev_cmd),
                worktrees=worktree_nodes,
            )
        )

    return Tree(
        projects=project_nodes,
        unassigned_sessions=unassigned,
        launchers=[launchers[name] for name in sorted(launchers)],
    )
