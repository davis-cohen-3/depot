from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.daemon.reconcile import prune_archived_workspaces, reconcile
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


def tagged_session(
    socket: str, session: str, chat_id: str, workspace_id: str | None = None
) -> None:
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", session], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", session, "@depot_chat_id", chat_id],
        check=True,
    )
    if workspace_id:
        subprocess.run(
            [
                "tmux",
                "-L",
                socket,
                "set-option",
                "-t",
                session,
                "@depot_workspace_id",
                workspace_id,
            ],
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
    tagged_session(socket, "chat-handmade", "uuid-stray", "workspace-stray")

    reconcile(store, socket)

    (chat,) = store.open_chats()
    assert chat.id == "uuid-stray"
    assert chat.tmux_session == "chat-handmade"
    assert chat.created_at != ""
    assert chat.workspace_id == "workspace-stray"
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


def test_reconcile_leaves_tombstoned_chat_hidden_even_with_live_session(
    socket: str, store: Store
) -> None:
    store.add_chat(manifest_chat("uuid-t", "chat-t"))
    store.trash_workspace_chats("depot", "main", at="2026-07-12T12:00:00+00:00")
    tagged_session(socket, "chat-t", "uuid-t")

    reconcile(store, socket)

    assert store.open_chats() == []
    assert store.manifest_chats() == []
    assert len(store.all_chats()) == 1


def test_prune_archived_drops_pairs_with_no_worktree_and_no_chats(store: Store) -> None:
    store.archive_workspace("depot", "gone", at="t")

    prune_archived_workspaces(store, set())

    assert store.archived_workspaces() == set()


def test_prune_archived_keeps_pairs_with_a_live_worktree(store: Store) -> None:
    store.archive_workspace("depot", "main", at="t")

    prune_archived_workspaces(store, {("depot", "main")})

    assert store.archived_workspaces() == {("depot", "main")}


def test_prune_archived_keeps_pairs_with_an_open_chat(store: Store) -> None:
    store.archive_workspace("depot", "main", at="t")
    store.add_chat(manifest_chat("uuid-open", "chat-open"))

    prune_archived_workspaces(store, set())

    assert store.archived_workspaces() == {("depot", "main")}
