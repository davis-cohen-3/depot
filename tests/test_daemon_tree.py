from __future__ import annotations

import subprocess
from pathlib import Path

from depot.config import LaunchPreset, Project
from depot.daemon import tmux
from depot.daemon.store import Session, Store
from depot.daemon.tree import build_tree


def make_project(tmp_path: Path) -> Project:
    repo = tmp_path / "repo"
    root = tmp_path / "worktrees"
    repo.mkdir()
    root.mkdir()
    subprocess.run(["git", "init", "-q", "-b", "main", str(repo)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-q",
            "-m",
            "init",
        ],
        check=True,
    )
    worktree = root / "main"
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "worktree",
            "add",
            "-q",
            "-b",
            "depot-main",
            str(worktree),
            "main",
        ],
        check=True,
    )
    return Project(name="depot", repo=repo, worktree_root=root)


def session(session_id: str, tmux_session: str) -> Session:
    return Session(
        id=session_id,
        project="depot",
        worktree="main",
        tmux_session=tmux_session,
        launcher="native",
        provider="native",
        kind="agent",
        created_at="2026-08-03T10:00:00+00:00",
        closed_at=None,
        last_seen_at="2026-08-03T10:00:00+00:00",
    )


def test_tree_projects_worktree_and_multiple_sessions_without_semantic_fields(
    tmp_path: Path,
) -> None:
    project = make_project(tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_session(session("one", "session-one"))
    store.add_session(session("two", "session-two"))
    socket = f"tree-{tmp_path.name}"
    tmux.ensure_server(socket)
    for name, session_id in (("session-one", "one"), ("session-two", "two")):
        subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", name], check=True)
        tmux.set_session_option(socket, name, tmux.SESSION_TAG, session_id)
        tmux.set_session_option(socket, name, tmux.KIND_TAG, "agent")
    try:
        tree = build_tree(
            store,
            socket,
            [project],
            {"native": LaunchPreset("native", "sleep 30", "native", "agent")},
        )

        worktree = tree["projects"][0]["worktrees"][0]
        assert {item["id"] for item in worktree["sessions"]} == {"one", "two"}
        assert worktree["missing"] is False
        assert "workspace_id" not in worktree
        assert "memory_initialized" not in worktree
        assert "setup" not in worktree
        assert "archived" not in worktree
        assert tree["unassigned_sessions"] == []
    finally:
        subprocess.run(["tmux", "-L", socket, "kill-server"], capture_output=True)


def test_tree_keeps_unknown_tagged_session_unassigned(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    store = Store(tmp_path / "depot.db")
    socket = f"tree-orphan-{tmp_path.name}"
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "orphan"], check=True)
    tmux.set_session_option(socket, "orphan", tmux.SESSION_TAG, "orphan-id")
    tmux.set_session_option(socket, "orphan", tmux.KIND_TAG, "terminal")
    try:
        tree = build_tree(store, socket, [project], {})

        assert tree["unassigned_sessions"][0]["id"] == "orphan-id"
        assert tree["unassigned_sessions"][0]["tmux_session"] == "orphan"
        assert tree["unassigned_sessions"][0]["kind"] == "terminal"
    finally:
        subprocess.run(["tmux", "-L", socket, "kill-server"], capture_output=True)
