from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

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


def other_chat(chat_id: str, workspace: str) -> Chat:
    return Chat(
        id=chat_id,
        project="depot",
        workspace=workspace,
        profile="claude",
        tmux_session=f"chat-{chat_id}",
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=None,
    )


def test_archive_and_unarchive_workspace_are_idempotent(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")

    store.archive_workspace("depot", "main", at="t1")
    store.archive_workspace("depot", "main", at="t2")

    assert store.archived_workspaces() == {("depot", "main")}

    store.unarchive_workspace("depot", "main")
    store.unarchive_workspace("depot", "main")

    assert store.archived_workspaces() == set()


def test_chats_for_returns_only_the_pairs_live_chats(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(other_chat("m1", "main"))
    store.add_chat(other_chat("o1", "other"))

    assert [c.id for c in store.chats_for("depot", "main")] == ["m1"]


def test_trash_workspace_chats_tombstones_hides_but_keeps_history(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    chat = make_chat()
    store.add_chat(chat)
    store.record_transition(chat.id, "running", "t1")

    store.trash_workspace_chats("depot", "main", at="2026-07-12T12:00:00+00:00")

    assert store.open_chats() == []
    assert store.chats_for("depot", "main") == []
    assert len(store.all_chats()) == 1
    assert store.latest_transition(chat.id) == ("running", "t1")


def test_trash_workspace_chats_clears_any_archived_row(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.archive_workspace("depot", "main", at="t1")

    store.trash_workspace_chats("depot", "main", at="t2")

    assert store.archived_workspaces() == set()


def test_manifest_chats_keeps_closed_but_drops_tombstoned(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    store.add_chat(make_chat())
    store.close_chat(make_chat().id, at="t1")

    assert [c.id for c in store.manifest_chats()] == [make_chat().id]

    store.trash_workspace_chats("depot", "main", at="t2")

    assert store.manifest_chats() == []


def test_migration_adds_trashed_at_to_a_preexisting_chats_table(tmp_path: Path) -> None:
    db = tmp_path / "depot.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE chats (id TEXT PRIMARY KEY, project TEXT NOT NULL,"
            " workspace TEXT NOT NULL, profile TEXT NOT NULL, tmux_session TEXT NOT NULL,"
            " created_at TEXT NOT NULL, closed_at TEXT)"
        )
        conn.execute("INSERT INTO chats VALUES ('old','depot','main','claude','chat-x','t',NULL)")
        conn.commit()

    store = Store(db)

    assert [c.id for c in store.open_chats()] == ["old"]
    store.trash_workspace_chats("depot", "main", at="t2")
    assert store.open_chats() == []


def test_migration_backfills_stable_workspace_identity_for_legacy_chats(tmp_path: Path) -> None:
    db = tmp_path / "depot.db"
    with sqlite3.connect(db) as conn:
        conn.execute(
            "CREATE TABLE chats (id TEXT PRIMARY KEY, project TEXT NOT NULL,"
            " workspace TEXT NOT NULL, profile TEXT NOT NULL, tmux_session TEXT NOT NULL,"
            " created_at TEXT NOT NULL, closed_at TEXT)"
        )
        conn.execute("INSERT INTO chats VALUES ('old','depot','main','claude','chat-x','t',NULL)")
        conn.commit()

    store = Store(db)
    chat = store.get_chat("old")

    assert chat.workspace_id
    workspace = store.get_workspace(chat.workspace_id)
    assert workspace.project == "depot"
    assert workspace.name == "main"


def test_add_chat_rejects_workspace_identity_for_another_pair(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    workspace_id = "019f77bb-7f19-77a3-9252-2b057256faa7"
    store.add_chat(
        Chat(
            id="chat-main",
            project="depot",
            workspace="main",
            profile="claude",
            tmux_session="chat-main",
            created_at="t1",
            closed_at=None,
            workspace_id=workspace_id,
        )
    )

    with pytest.raises(ValueError, match="workspace identity"):
        store.add_chat(
            Chat(
                id="chat-other",
                project="depot",
                workspace="other",
                profile="codex",
                tmux_session="chat-other",
                created_at="t2",
                closed_at=None,
                workspace_id=workspace_id,
            )
        )


def test_ensure_workspace_is_idempotent_and_rejects_conflicting_identity(tmp_path: Path) -> None:
    store = Store(tmp_path / "depot.db")
    workspace_id = "019f77bb-7f19-77a3-9252-2b057256faa7"

    first = store.ensure_workspace(
        workspace_id=workspace_id,
        project="depot",
        name="main",
        repo_path="/repo/depot",
        worktree_path="/worktrees/depot/main",
        registered_at="t1",
        initialized_at="t1",
    )
    second = store.ensure_workspace(
        workspace_id=workspace_id,
        project="depot",
        name="main",
        repo_path="/repo/depot",
        worktree_path="/worktrees/depot/main",
        registered_at="t2",
        initialized_at="t2",
    )

    assert second == first
    with pytest.raises(ValueError, match="different worktree"):
        store.ensure_workspace(
            workspace_id=workspace_id,
            project="depot",
            name="main",
            repo_path="/repo/depot",
            worktree_path="/worktrees/depot/other",
            registered_at="t2",
            initialized_at="t2",
        )
    with pytest.raises(ValueError, match="already registered"):
        store.ensure_workspace(
            workspace_id="019f77bb-7f19-77a3-9252-2b057256faa8",
            project="depot",
            name="main",
            repo_path="/repo/depot",
            worktree_path="/worktrees/depot/main",
            registered_at="t2",
            initialized_at="t2",
        )


def test_setup_run_state_persists_across_store_restarts(tmp_path: Path) -> None:
    db = tmp_path / "depot.db"
    store = Store(db)
    workspace = store.ensure_workspace(
        workspace_id="019f77bb-7f19-77a3-9252-2b057256faa7",
        project="depot",
        name="main",
        repo_path="/repo/depot",
        worktree_path="/worktrees/depot/main",
        registered_at="t1",
        initialized_at="t1",
    )

    started = store.start_setup_run(
        run_id="setup-1",
        workspace_id=workspace.id,
        command="make setup",
        log_path="/state/setup-1.log",
        started_at="t2",
    )

    assert started.status == "running"
    Store(db).finish_setup_run("setup-1", status="failed", finished_at="t3", exit_code=7)
    latest = Store(db).latest_setup_run(workspace.id)
    assert latest.status == "failed"
    assert latest.exit_code == 7
    assert latest.log_path == "/state/setup-1.log"
