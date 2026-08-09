from __future__ import annotations

import sqlite3
from pathlib import Path

from depot.daemon.store import Session, Store


def session(session_id: str, worktree: str = "main", *, closed_at: str | None = None) -> Session:
    return Session(
        id=session_id,
        project="depot",
        worktree=worktree,
        tmux_session=f"session-{session_id}",
        launcher="native",
        provider="native",
        kind="agent",
        created_at="2026-08-03T10:00:00+00:00",
        closed_at=closed_at,
        last_seen_at="2026-08-03T10:00:00+00:00",
    )


def test_fresh_store_contains_only_the_operational_tables(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    with sqlite3.connect(store.path) as connection:
        tables = {
            row[0]
            for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")
        }
    assert tables == {"chats", "dev_ports"}


def test_multiple_sessions_round_trip_on_one_worktree(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    one = session("one")
    two = session("two")

    store.add_session(one)
    store.add_session(two)

    assert store.open_sessions() == [one, two]
    assert store.sessions_for("depot", "main") == [one, two]
    assert store.get_session("one") == one


def test_session_lifecycle_updates_only_operational_fields(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_session(session("one"))

    store.touch_session("one", "2026-08-03T10:00:01+00:00")
    store.close_session("one", "2026-08-03T10:00:02+00:00")
    assert store.open_sessions() == []
    assert store.get_session("one").closed_at == "2026-08-03T10:00:02+00:00"  # type: ignore[union-attr]

    store.reopen_session("one", "session-reopened", "2026-08-03T10:00:03+00:00")
    reopened = store.get_session("one")
    assert reopened is not None
    assert reopened.tmux_session == "session-reopened"
    assert reopened.closed_at is None


def test_existing_legacy_database_opens_without_creating_or_consulting_semantic_tables(
    tmp_path: Path,
) -> None:
    path = tmp_path / "depot.db"
    with sqlite3.connect(path) as connection:
        connection.executescript(
            """
            CREATE TABLE chats (
              id TEXT PRIMARY KEY, project TEXT NOT NULL, workspace TEXT NOT NULL,
              profile TEXT NOT NULL, tmux_session TEXT NOT NULL, created_at TEXT NOT NULL,
              closed_at TEXT, workspace_id TEXT, trashed_at TEXT
            );
            CREATE TABLE workspaces (id TEXT PRIMARY KEY, project TEXT, name TEXT);
            CREATE TABLE transitions (chat_id TEXT, state TEXT, at TEXT);
            CREATE TABLE archived_workspaces (project TEXT, workspace TEXT, archived_at TEXT);
            INSERT INTO chats
              (id, project, workspace, profile, tmux_session, created_at, closed_at, workspace_id)
              VALUES ('legacy', 'depot', 'main', 'claude', 'chat-old', 't', NULL, 'old-ws');
            INSERT INTO workspaces VALUES ('old-ws', 'depot', 'main');
            INSERT INTO transitions VALUES ('legacy', 'done', 't');
            INSERT INTO archived_workspaces VALUES ('depot', 'old', 't');
            """
        )

    store = Store(path)
    migrated = store.get_session("legacy")

    assert migrated is not None
    assert migrated.worktree == "main"
    assert migrated.launcher == "claude"
    with sqlite3.connect(path) as connection:
        assert connection.execute("SELECT COUNT(*) FROM workspaces").fetchone() == (1,)
        assert connection.execute("SELECT COUNT(*) FROM transitions").fetchone() == (1,)
        assert connection.execute("SELECT COUNT(*) FROM archived_workspaces").fetchone() == (1,)


def test_dev_port_ledger_records_overwrites_and_deletes(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    assert store.last_dev_port("depot", "main") is None
    store.record_dev_port("depot", "main", 43111, "2026-08-09T00:00:00+00:00")
    assert store.last_dev_port("depot", "main") == 43111
    store.record_dev_port("depot", "main", 43222, "2026-08-09T01:00:00+00:00")
    assert store.last_dev_port("depot", "main") == 43222
    store.delete_dev_port("depot", "main")
    assert store.last_dev_port("depot", "main") is None


def test_dev_port_ledger_is_scoped_per_worktree(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    store.record_dev_port("depot", "feat", 43111, "2026-08-09T00:00:00+00:00")

    assert store.last_dev_port("depot", "main") is None
    assert store.last_dev_port("other", "feat") is None
    assert store.last_dev_port("depot", "feat") == 43111
