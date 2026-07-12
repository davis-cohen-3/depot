from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.daemon.reconcile import reconcile
from depot.daemon.store import Chat, Store


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    subprocess.run(
        ["tmux", "-L", name, "start-server", ";", "set-option", "-s", "exit-empty", "off"],
        check=True,
    )
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


@pytest.fixture
def store(tmp_path: Path) -> Store:
    return Store(tmp_path / "depot.db")


def tagged_session(socket: str, session: str, chat_id: str) -> None:
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", session], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", session, "@depot_chat_id", chat_id],
        check=True,
    )


def manifest_chat(chat_id: str, session: str, closed_at: str | None = None) -> Chat:
    return Chat(
        id=chat_id,
        project="depot",
        workspace="main",
        profile="claude",
        tmux_session=session,
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=closed_at,
    )


def test_live_tagged_session_keeps_chat_open_matched_by_id(socket: str, store: Store) -> None:
    store.add_chat(manifest_chat("uuid-1", "chat-oldname"))
    tagged_session(socket, "chat-newname", "uuid-1")

    reconcile(store, socket)

    (chat,) = store.open_chats()
    assert chat.id == "uuid-1"
    assert chat.tmux_session == "chat-newname"


def test_chat_without_live_session_is_closed(socket: str, store: Store) -> None:
    store.add_chat(manifest_chat("uuid-gone", "chat-dead"))

    reconcile(store, socket)

    assert store.open_chats() == []
    (chat,) = store.all_chats()
    assert chat.closed_at is not None


def test_unknown_tagged_session_is_adopted(socket: str, store: Store) -> None:
    tagged_session(socket, "chat-handmade", "uuid-stray")

    reconcile(store, socket)

    (chat,) = store.open_chats()
    assert chat.id == "uuid-stray"
    assert chat.tmux_session == "chat-handmade"
    assert chat.created_at != ""
    assert (chat.project, chat.workspace, chat.profile) == ("", "", "")


def test_untagged_sessions_are_ignored(socket: str, store: Store) -> None:
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "not-ours"], check=True)

    reconcile(store, socket)

    assert store.all_chats() == []


def test_closed_chat_with_live_session_is_reopened(socket: str, store: Store) -> None:
    store.add_chat(manifest_chat("uuid-back", "chat-x", closed_at="2026-07-11T09:00:00+00:00"))
    tagged_session(socket, "chat-x", "uuid-back")

    reconcile(store, socket)

    (chat,) = store.open_chats()
    assert chat.id == "uuid-back"
    assert chat.closed_at is None
