"""Depot-local operational state (chats manifest) — never the Life OS ledger."""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass, fields
from pathlib import Path
from typing import Iterator

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL, workspace TEXT NOT NULL, profile TEXT NOT NULL,
  tmux_session TEXT NOT NULL,
  created_at TEXT NOT NULL, closed_at TEXT
);
CREATE TABLE IF NOT EXISTS transitions (chat_id TEXT NOT NULL, state TEXT NOT NULL, at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS notified (chat_id TEXT NOT NULL, state TEXT NOT NULL, sent_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS pending_seeds (chat_id TEXT PRIMARY KEY, prompt TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS archived_workspaces (
  project TEXT NOT NULL, workspace TEXT NOT NULL, archived_at TEXT NOT NULL,
  UNIQUE(project, workspace)
);
"""


@dataclass(frozen=True)
class Chat:
    id: str
    project: str
    workspace: str
    profile: str
    tmux_session: str
    created_at: str
    closed_at: str | None


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._migrate(conn)

    def _migrate(self, conn: sqlite3.Connection) -> None:
        # Additive, not a rewrite: prod chats rows exist, and CREATE TABLE IF NOT EXISTS
        # never alters an existing table — so add trashed_at only when it is missing.
        columns = {row[1] for row in conn.execute("PRAGMA table_info(chats)")}
        if "trashed_at" not in columns:
            conn.execute("ALTER TABLE chats ADD COLUMN trashed_at TEXT")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path)) as conn, conn:
            yield conn

    def add_chat(self, chat: Chat) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO chats (id, project, workspace, profile, tmux_session, created_at, closed_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    chat.id,
                    chat.project,
                    chat.workspace,
                    chat.profile,
                    chat.tmux_session,
                    chat.created_at,
                    chat.closed_at,
                ),
            )

    def close_chat(self, chat_id: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute("UPDATE chats SET closed_at = ? WHERE id = ?", (at, chat_id))

    def reopen_chat(self, chat_id: str, tmux_session: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE chats SET closed_at = NULL, tmux_session = ? WHERE id = ?",
                (tmux_session, chat_id),
            )

    def get_chat(self, chat_id: str) -> Chat | None:
        columns = ", ".join(field.name for field in fields(Chat))
        with self._connect() as conn:
            row = conn.execute(f"SELECT {columns} FROM chats WHERE id = ?", (chat_id,)).fetchone()
        return Chat(*row) if row else None

    def set_pending_seed(self, chat_id: str, prompt: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO pending_seeds (chat_id, prompt) VALUES (?, ?)"
                " ON CONFLICT (chat_id) DO UPDATE SET prompt = excluded.prompt",
                (chat_id, prompt),
            )

    def pending_seed(self, chat_id: str) -> str | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT prompt FROM pending_seeds WHERE chat_id = ?", (chat_id,)
            ).fetchone()
        return row[0] if row else None

    def clear_pending_seed(self, chat_id: str) -> None:
        with self._connect() as conn:
            conn.execute("DELETE FROM pending_seeds WHERE chat_id = ?", (chat_id,))

    def record_transition(self, chat_id: str, state: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO transitions (chat_id, state, at) VALUES (?, ?, ?)",
                (chat_id, state, at),
            )

    def latest_transition(self, chat_id: str) -> tuple[str, str] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT state, at FROM transitions WHERE chat_id = ? ORDER BY rowid DESC LIMIT 1",
                (chat_id,),
            ).fetchone()
        return (row[0], row[1]) if row else None

    def mark_notified(self, chat_id: str, state: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO notified (chat_id, state, sent_at) VALUES (?, ?, ?)",
                (chat_id, state, at),
            )

    def was_notified(self, chat_id: str, state: str, at: str) -> bool:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT 1 FROM notified WHERE chat_id = ? AND state = ? AND sent_at = ?",
                (chat_id, state, at),
            ).fetchone()
        return row is not None

    def open_chats(self) -> list[Chat]:
        return self._select("WHERE closed_at IS NULL AND trashed_at IS NULL")

    def manifest_chats(self) -> list[Chat]:
        # Every non-tombstoned chat (open OR closed) — reconcile matches these against tmux.
        return self._select("WHERE trashed_at IS NULL")

    def all_chats(self) -> list[Chat]:
        return self._select("")

    def chats_for(self, project: str, workspace: str) -> list[Chat]:
        return self._select_where(
            "WHERE project = ? AND workspace = ? AND trashed_at IS NULL", (project, workspace)
        )

    def _select(self, where: str) -> list[Chat]:
        return self._select_where(where, ())

    def _select_where(self, where: str, params: tuple[str, ...]) -> list[Chat]:
        # `where` is internal-only literal text — only `params` may carry caller input.
        columns = ", ".join(field.name for field in fields(Chat))
        with self._connect() as conn:
            rows = conn.execute(f"SELECT {columns} FROM chats {where}", params).fetchall()
        return [Chat(*row) for row in rows]

    def archive_workspace(self, project: str, workspace: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR IGNORE INTO archived_workspaces (project, workspace, archived_at)"
                " VALUES (?, ?, ?)",
                (project, workspace, at),
            )

    def unarchive_workspace(self, project: str, workspace: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM archived_workspaces WHERE project = ? AND workspace = ?",
                (project, workspace),
            )

    def archived_workspaces(self) -> set[tuple[str, str]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT project, workspace FROM archived_workspaces").fetchall()
        return {(row[0], row[1]) for row in rows}

    def trash_workspace_chats(self, project: str, workspace: str, at: str) -> None:
        # Tombstone (not purge): stamp trashed_at on the pair's live chats and drop any
        # archived row — one transaction. Child rows stay as the audit trail.
        with self._connect() as conn:
            conn.execute(
                "UPDATE chats SET trashed_at = ?"
                " WHERE project = ? AND workspace = ? AND trashed_at IS NULL",
                (at, project, workspace),
            )
            conn.execute(
                "DELETE FROM archived_workspaces WHERE project = ? AND workspace = ?",
                (project, workspace),
            )
