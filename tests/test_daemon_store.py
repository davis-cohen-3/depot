from __future__ import annotations

from pathlib import Path

from depot.daemon.store import Chat, Store


def make_chat(chat_id: str = "11111111-aaaa-bbbb-cccc-000000000001") -> Chat:
    return Chat(
        id=chat_id,
        project="depot",
        workspace="main",
        profile="claude",
        tmux_session="chat-1a2b3c4d",
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=None,
    )


def test_migration_is_idempotent_and_creates_schema(tmp_path: Path) -> None:
    db = tmp_path / "depot.db"

    Store(db)
    store = Store(db)

    assert store.open_chats() == []


def test_add_chat_round_trips_through_open_chats(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    chat = make_chat()

    store.add_chat(chat)

    assert store.open_chats() == [chat]


def test_close_chat_stamps_closed_at_but_keeps_row(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    chat = make_chat()
    store.add_chat(chat)

    store.close_chat(chat.id, at="2026-07-11T11:00:00+00:00")

    assert store.open_chats() == []
    (kept,) = store.all_chats()
    assert kept.closed_at == "2026-07-11T11:00:00+00:00"
    assert kept.id == chat.id


def test_reopen_chat_clears_closed_at_and_updates_session(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    chat = make_chat()
    store.add_chat(chat)
    store.close_chat(chat.id, at="2026-07-11T11:00:00+00:00")

    store.reopen_chat(chat.id, tmux_session="chat-renamed")

    (reopened,) = store.open_chats()
    assert reopened.closed_at is None
    assert reopened.tmux_session == "chat-renamed"


def test_chats_persist_across_store_reopen(tmp_path: Path) -> None:
    db = tmp_path / "depot.db"
    Store(db).add_chat(make_chat())

    assert Store(db).open_chats() == [make_chat()]


def test_get_chat_finds_by_id_or_none(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    chat = make_chat()
    store.add_chat(chat)

    assert store.get_chat(chat.id) == chat
    assert store.get_chat("no-such-chat") is None


def test_pending_seed_round_trips_and_defaults_to_none(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    chat = make_chat()
    store.add_chat(chat)

    store.set_pending_seed(chat.id, "fix the bug")

    assert store.pending_seed(chat.id) == "fix the bug"
    assert store.pending_seed("no-such-chat") is None


def test_clear_pending_seed_removes_it(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.set_pending_seed("c1", "seed")

    store.clear_pending_seed("c1")

    assert store.pending_seed("c1") is None


def test_latest_transition_is_none_then_most_recent(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    assert store.latest_transition("c1") is None

    store.record_transition("c1", "running", "2026-07-12T10:00:00+00:00")
    store.record_transition("c1", "needs-input", "2026-07-12T10:00:05+00:00")

    assert store.latest_transition("c1") == ("needs-input", "2026-07-12T10:00:05+00:00")


def test_transitions_are_isolated_per_chat(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.record_transition("c1", "running", "2026-07-12T10:00:00+00:00")
    store.record_transition("c2", "done", "2026-07-12T10:00:01+00:00")

    assert store.latest_transition("c1") == ("running", "2026-07-12T10:00:00+00:00")


def test_notify_debounce_is_keyed_by_chat_state_and_time(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    assert store.was_notified("c1", "needs-input", "t1") is False

    store.mark_notified("c1", "needs-input", "t1")

    assert store.was_notified("c1", "needs-input", "t1") is True
    # a later transition into the same state (different at) is NOT yet notified
    assert store.was_notified("c1", "needs-input", "t2") is False


def test_pending_seed_survives_store_reopen_on_existing_db(tmp_path: Path) -> None:
    db = tmp_path / "depot.db"
    first = Store(db)
    first.add_chat(make_chat())

    Store(db).set_pending_seed(make_chat().id, "seed me")

    assert Store(db).pending_seed(make_chat().id) == "seed me"
