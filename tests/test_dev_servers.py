from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.config import Project
from depot.daemon import dev_servers, tmux


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    tmux.ensure_server(name)
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


def project(tmp_path: Path, name: str = "melting-v1", dev_cmd: str = "sleep 30") -> Project:
    return Project(name=name, repo=Path("/repo"), worktree_root=tmp_path, dev_cmd=dev_cmd)


def _new(socket: str, name: str, *args: str) -> None:
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", name, *args], check=True)


def _wait_dead(socket: str, session: str) -> None:
    for _ in range(200):
        state = tmux.pane_state(socket, session)
        if state is not None and state.dead:
            return
        subprocess.run(["sleep", "0.02"])
    raise AssertionError(f"{session} never went dead")


# --- project_dev_worktrees ---------------------------------------------------


def test_project_dev_worktrees_returns_matching_worktree_names(socket: str) -> None:
    _new(socket, "dev-melting-v1--feat-x")
    _new(socket, "dev-melting-v1--main")

    assert dev_servers.project_dev_worktrees(socket, "melting-v1") == ["feat-x", "main"]


def test_project_dev_worktrees_excludes_other_projects_and_non_dev(socket: str) -> None:
    _new(socket, "dev-melting-v1--main")
    _new(socket, "dev-melting-v2--main")
    _new(socket, "chat-abc")

    assert dev_servers.project_dev_worktrees(socket, "melting-v1") == ["main"]


def test_project_dev_worktrees_is_empty_without_sessions(socket: str) -> None:
    assert dev_servers.project_dev_worktrees(socket, "melting-v1") == []


# --- all_dev_ports -----------------------------------------------------------


def test_all_dev_ports_collects_depot_port_from_dev_sessions(socket: str) -> None:
    _new(socket, "dev-a--main", "-e", "DEPOT_PORT=43001")
    _new(socket, "dev-b--main", "-e", "DEPOT_PORT=43002")

    assert dev_servers.all_dev_ports(socket) == {43001, 43002}


def test_all_dev_ports_ignores_non_dev_and_portless_sessions(socket: str) -> None:
    _new(socket, "chat-abc", "-e", "DEPOT_PORT=43999")
    _new(socket, "dev-a--main")  # no DEPOT_PORT

    assert dev_servers.all_dev_ports(socket) == set()


# --- start_dev_server --------------------------------------------------------


def test_start_dev_server_names_tags_and_injects_env(socket: str, tmp_path: Path) -> None:
    ok, session = dev_servers.start_dev_server(
        socket,
        project=project(tmp_path),
        worktree="feat-x",
        worktree_path=str(tmp_path),
        port=43123,
    )

    assert (ok, session) == (True, "dev-melting-v1--feat-x")
    assert tmux.get_session_option(socket, session, tmux.DEV_TAG) == "melting-v1--feat-x"
    shown = subprocess.run(
        ["tmux", "-L", socket, "show-environment", "-t", session],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "DEPOT_PORT=43123" in shown
    assert "DEPOT_PROJECT=melting-v1" in shown
    assert "DEPOT_WORKTREE=feat-x" in shown


def test_start_dev_server_keeps_dead_pane_inspectable(socket: str, tmp_path: Path) -> None:
    ok, session = dev_servers.start_dev_server(
        socket,
        project=project(tmp_path, dev_cmd="sh -c 'sleep 0.3; exit 1'"),
        worktree="crash",
        worktree_path=str(tmp_path),
        port=43124,
    )
    assert ok is True

    _wait_dead(socket, session)

    assert tmux.has_session(socket, session) is True


def test_start_dev_server_duplicate_name_reports_failure(socket: str, tmp_path: Path) -> None:
    _new(socket, "dev-melting-v1--dup")

    ok, error = dev_servers.start_dev_server(
        socket,
        project=project(tmp_path),
        worktree="dup",
        worktree_path=str(tmp_path),
        port=43125,
    )

    assert ok is False
    assert "duplicate" in error


# --- dev_server_status -------------------------------------------------------


def _status_of(socket: str, project: str, worktree: str) -> dev_servers.DevServerStatus | None:
    # The tree fetches both batches once and hands them down; mirror that here.
    return dev_servers.dev_server_status(
        socket, project, worktree, tmux.session_tags(socket), tmux.pane_states(socket)
    )


def test_dev_server_status_is_none_without_a_session(socket: str) -> None:
    assert dev_servers.dev_server_status(socket, "melting-v1", "main", {}, {}) is None


def test_dev_server_status_is_none_for_untagged_collision(socket: str) -> None:
    _new(socket, "dev-melting-v1--main")  # occupies the name but carries no @depot_dev tag

    status = _status_of(socket, "melting-v1", "main")

    assert status is None


def test_dev_server_status_reports_running_with_port(socket: str, tmp_path: Path) -> None:
    _, session = dev_servers.start_dev_server(
        socket,
        project=project(tmp_path),
        worktree="main",
        worktree_path=str(tmp_path),
        port=43126,
    )

    status = _status_of(socket, "melting-v1", "main")

    assert status == dev_servers.DevServerStatus(session=session, state="running", port=43126)


def test_dev_server_status_reports_crashed_after_exit(socket: str, tmp_path: Path) -> None:
    _, session = dev_servers.start_dev_server(
        socket,
        project=project(tmp_path, dev_cmd="sh -c 'sleep 0.3; exit 1'"),
        worktree="main",
        worktree_path=str(tmp_path),
        port=43127,
    )
    _wait_dead(socket, session)

    status = _status_of(socket, "melting-v1", "main")

    assert status is not None
    assert status.state == "crashed"
    assert status.port == 43127
