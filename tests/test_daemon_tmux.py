from __future__ import annotations

import subprocess
import uuid
from typing import Iterator

import pytest

from depot.daemon import tmux


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


def test_server_alive_is_false_for_never_started_socket(socket: str) -> None:
    assert tmux.server_alive(socket) is False


def test_list_sessions_is_empty_when_no_server(socket: str) -> None:
    assert tmux.list_sessions(socket) == []


def test_ensure_server_leaves_live_server_with_zero_sessions(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.server_alive(socket) is True
    assert tmux.list_sessions(socket) == []


def test_ensure_server_is_idempotent_and_preserves_sessions(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-abc"], check=True)

    tmux.ensure_server(socket)

    assert tmux.list_sessions(socket) == ["chat-abc"]


def test_has_session_tracks_session_existence(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.has_session(socket, "chat-abc") is False

    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-abc"], check=True)

    assert tmux.has_session(socket, "chat-abc") is True


def test_has_session_requires_exact_match_not_prefix(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-abcdef"], check=True)

    assert tmux.has_session(socket, "chat-abc") is False


def test_list_sessions_returns_all_names(socket: str) -> None:
    tmux.ensure_server(socket)
    for name in ("chat-abc", "dev-depot--main"):
        subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", name], check=True)

    assert sorted(tmux.list_sessions(socket)) == ["chat-abc", "dev-depot--main"]


def test_session_chat_ids_maps_tagged_and_untagged(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-1a2b3c4d"], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", "chat-1a2b3c4d", "@depot_chat_id", "uuid-1"],
        check=True,
    )
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "plain"], check=True)

    assert tmux.session_chat_ids(socket) == {"chat-1a2b3c4d": "uuid-1", "plain": None}


def test_get_session_option_reads_tag_or_none(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "dev-x"], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", "dev-x", "@depot_dev", "depot--main"],
        check=True,
    )

    assert tmux.get_session_option(socket, "dev-x", "@depot_dev") == "depot--main"
    assert tmux.get_session_option(socket, "dev-x", "@depot_chat_id") is None
    assert tmux.get_session_option(socket, "no-such", "@depot_dev") is None


def test_new_viewer_session_groups_to_target_and_kills_cleanly(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-base"], check=True)

    tmux.new_viewer_session(socket, "view-abc", target="chat-base")

    assert tmux.has_session(socket, "view-abc") is True
    group = subprocess.run(
        ["tmux", "-L", socket, "display-message", "-p", "-t", "view-abc", "#{session_group}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert group != ""

    tmux.kill_session(socket, "view-abc")

    assert tmux.has_session(socket, "view-abc") is False
    assert tmux.has_session(socket, "chat-base") is True


def test_set_session_option_is_readable_back(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-s"], check=True)

    tmux.set_session_option(socket, "chat-s", "@depot_chat_id", "uuid-42")

    assert tmux.get_session_option(socket, "chat-s", "@depot_chat_id") == "uuid-42"


def test_set_global_option_is_readable_back(socket: str) -> None:
    tmux.ensure_server(socket)

    tmux.set_global_option(socket, "aggressive-resize", "on")

    shown = subprocess.run(
        ["tmux", "-L", socket, "show-options", "-g", "aggressive-resize"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert shown.stdout.strip() == "aggressive-resize on"
