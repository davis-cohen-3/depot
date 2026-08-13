from __future__ import annotations

from pathlib import Path

from depot.daemon import tmux
from depot.daemon.reconcile import reconcile
from depot.daemon.store import Session, Store


def make_session(session_id: str, tmux_session: str = "session-old") -> Session:
    return Session(
        id=session_id,
        project="depot",
        worktree="main",
        tmux_session=tmux_session,
        launcher="native",
        provider=None,
        kind="agent",
        created_at="2026-08-03T10:00:00+00:00",
        closed_at=None,
        last_seen_at=None,
    )


def test_live_new_tags_reopen_and_touch_without_duplicate_rows(tmp_path: Path, monkeypatch) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_session(make_session("known"))
    monkeypatch.setattr(
        tmux,
        "session_tags",
        lambda _socket: {
            "session-live": tmux.SessionTags("known", "agent", None),
        },
    )

    reconcile(store, "socket")

    known = store.get_session("known")
    assert known is not None
    assert known.tmux_session == "session-live"
    assert known.closed_at is None
    assert len(store.all_sessions()) == 1


def test_missing_open_sessions_are_closed_and_not_killed(tmp_path: Path, monkeypatch) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_session(make_session("gone"))
    monkeypatch.setattr(tmux, "session_tags", lambda _socket: {})

    reconcile(store, "socket")

    assert store.open_sessions() == []
    assert store.get_session("gone") is not None


def test_unknown_tagged_session_is_adopted_as_unassigned(tmp_path: Path, monkeypatch) -> None:
    store = Store(tmp_path / "depot.db")
    monkeypatch.setattr(
        tmux,
        "session_tags",
        lambda _socket: {
            "orphan": tmux.SessionTags("orphan-id", "terminal", None),
        },
    )

    reconcile(store, "socket")

    adopted = store.get_session("orphan-id")
    assert adopted is not None
    assert adopted.project == ""
    assert adopted.worktree == ""
    assert adopted.kind == "terminal"


def test_unrecognized_legacy_kind_adopts_as_agent_instead_of_crashing_boot(
    tmp_path: Path, monkeypatch
) -> None:
    # `session_tags` already drops a kind outside the vocabulary to None (see test_daemon_tmux);
    # a legacy row still has to adopt rather than blow up inside lifespan.
    store = Store(tmp_path / "depot.db")
    monkeypatch.setattr(
        tmux,
        "session_tags",
        lambda _socket: {
            "chat-poisoned": tmux.SessionTags(None, None, "legacy-poisoned"),
            "session-ok": tmux.SessionTags("ok-id", "terminal", None),
        },
    )

    reconcile(store, "socket")

    adopted = store.get_session("legacy-poisoned")
    assert adopted is not None
    assert adopted.kind == "agent"
    assert store.get_session("ok-id") is not None


def test_legacy_chat_tag_reuses_existing_session_without_workspace_lookup(
    tmp_path: Path, monkeypatch
) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_session(make_session("legacy"))
    monkeypatch.setattr(
        tmux,
        "session_tags",
        lambda _socket: {
            "chat-upgraded": tmux.SessionTags(None, None, "legacy"),
        },
    )

    reconcile(store, "socket")

    session = store.get_session("legacy")
    assert session is not None
    assert session.tmux_session == "chat-upgraded"
    assert len(store.all_sessions()) == 1
