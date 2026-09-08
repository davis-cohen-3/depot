from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.daemon import tmux


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


def new(socket: str, name: str, *args: str) -> None:
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", name, *args], check=True)


def show_option(socket: str, session: str, option: str) -> str:
    return subprocess.run(
        ["tmux", "-L", socket, "show-options", "-t", session, "-v", option],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def test_server_lifecycle_and_exact_session_matching(socket: str) -> None:
    assert tmux.server_alive(socket) is False
    tmux.ensure_server(socket)
    assert tmux.server_alive(socket) is True
    assert tmux.list_sessions(socket) == []

    new(socket, "session-abcdef")
    assert tmux.has_session(socket, "session-abcdef") is True
    assert tmux.has_session(socket, "session-abc") is False


def test_session_tags_read_new_and_migration_identity(socket: str) -> None:
    tmux.ensure_server(socket)
    new(socket, "session-one")
    tmux.set_session_option(socket, "session-one", tmux.SESSION_TAG, "id-one")
    tmux.set_session_option(socket, "session-one", tmux.KIND_TAG, "agent")
    new(socket, "legacy")
    tmux.set_session_option(socket, "legacy", "@depot_chat_id", "old-id")
    new(socket, "poisoned")
    tmux.set_session_option(socket, "poisoned", tmux.SESSION_TAG, "id-poisoned")
    tmux.set_session_option(socket, "poisoned", tmux.KIND_TAG, "banana")
    new(socket, "plain")

    tags = tmux.session_tags(socket)

    assert tags["session-one"] == tmux.SessionTags("id-one", "agent", None)
    assert tags["legacy"] == tmux.SessionTags(None, None, "old-id")
    # The kind option is human-editable; anything outside the vocabulary reads as untagged.
    assert tags["poisoned"] == tmux.SessionTags("id-poisoned", None, None)
    assert tags["plain"] == tmux.SessionTags(None, None, None)


def test_new_session_sets_cwd_and_operational_environment(socket: str, tmp_path: Path) -> None:
    tmux.ensure_server(socket)

    ok, error = tmux.new_session(
        socket,
        "session-one",
        cwd=str(tmp_path),
        command="sleep 30",
        env_vars={"DEPOT_PROJECT": "depot", "DEPOT_WORKTREE": "main"},
    )

    assert (ok, error) == (True, "")
    pane_path = subprocess.run(
        [
            "tmux",
            "-L",
            socket,
            "display-message",
            "-p",
            "-t",
            "session-one",
            "#{pane_current_path}",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert Path(pane_path).resolve() == tmp_path.resolve()
    assert tmux.session_env_var(socket, "session-one", "DEPOT_PROJECT") == "depot"


def test_new_session_duplicate_name_fails(socket: str, tmp_path: Path) -> None:
    tmux.ensure_server(socket)
    new(socket, "session-one")

    ok, error = tmux.new_session(socket, "session-one", str(tmp_path), "sleep 30", {})

    assert ok is False
    assert error


def test_viewer_session_is_grouped_and_can_be_killed(socket: str) -> None:
    tmux.ensure_server(socket)
    new(socket, "session-base")

    tmux.new_viewer_session(socket, "view-one", "session-base")
    assert tmux.has_session(socket, "view-one") is True
    assert subprocess.run(
        ["tmux", "-L", socket, "display-message", "-p", "-t", "view-one", "#{session_group}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()

    tmux.kill_session(socket, "view-one")
    assert tmux.has_session(socket, "view-one") is False
    assert tmux.has_session(socket, "session-base") is True


def test_viewer_session_hides_the_tmux_status_bar(socket: str) -> None:
    tmux.ensure_server(socket)
    new(socket, "session-base")

    tmux.new_viewer_session(socket, "view-one", "session-base")

    assert show_option(socket, "view-one", "status") == "off"
    assert show_option(socket, "session-base", "status") != "off"


def test_pane_state_reports_alive_and_dead_processes(socket: str) -> None:
    tmux.ensure_server(socket)
    new(socket, "live", "sleep 30")
    new(socket, "dead", "sh -c 'exit 3'")
    subprocess.run(["tmux", "-L", socket, "set-option", "-g", "remain-on-exit", "on"], check=True)

    for _ in range(100):
        state = tmux.pane_state(socket, "dead")
        if state is not None and state.dead:
            break
        subprocess.run(["sleep", "0.02"])

    assert tmux.pane_state(socket, "live").dead is False  # type: ignore[union-attr]
    dead = tmux.pane_state(socket, "dead")
    assert dead is not None and dead.dead and dead.exit_status == 3
    assert tmux.pane_state(socket, "missing") is None


def test_dev_session_helpers_use_reserved_tagged_namespace(socket: str) -> None:
    tmux.ensure_server(socket)
    assert tmux.dev_session_name("depot", "feat-x") == "dev-depot--feat-x"
    assert tmux.dev_session_live(socket, "depot", "main") is False
    new(socket, "dev-depot--main")
    assert tmux.dev_session_live(socket, "depot", "main") is True


def test_ensure_server_makes_remain_on_exit_the_global_default(socket: str) -> None:
    tmux.ensure_server(socket)

    new(socket, "instant", "sh -c 'exit 3'")

    for _ in range(100):
        state = tmux.pane_state(socket, "instant")
        if state is not None and state.dead:
            break
        subprocess.run(["sleep", "0.02"])
    assert tmux.has_session(socket, "instant") is True
    dead = tmux.pane_state(socket, "instant")
    assert dead is not None and dead.dead and dead.exit_status == 3


def test_pane_states_batches_every_session_including_dead_panes(socket: str) -> None:
    tmux.ensure_server(socket)
    new(socket, "alive", "sleep 30")
    new(socket, "gone", "sh -c 'exit 3'")
    subprocess.run(["tmux", "-L", socket, "new-window", "-t", "alive", "sleep 30"], check=True)
    for _ in range(100):
        if (tmux.pane_states(socket).get("gone") or tmux.PaneState(False, None, "")).dead:
            break
        subprocess.run(["sleep", "0.02"])

    states = tmux.pane_states(socket)

    assert set(states) == {"alive", "gone"}
    assert states["gone"].dead is True
    assert states["gone"].exit_status == 3
    assert states["alive"].dead is False
    # One row per session — the batch must agree with the single-session lookup it replaces.
    assert states["alive"] == tmux.pane_state(socket, "alive")
    assert states["gone"] == tmux.pane_state(socket, "gone")


def test_session_tags_expose_the_dev_tag_without_a_second_call(socket: str) -> None:
    tmux.ensure_server(socket)
    new(socket, "dev-depot--main")
    tmux.set_session_option(socket, "dev-depot--main", tmux.DEV_TAG, "depot--main")
    new(socket, "untagged")

    tags = tmux.session_tags(socket)

    assert tags["dev-depot--main"].dev == "depot--main"
    assert tags["untagged"].dev is None
