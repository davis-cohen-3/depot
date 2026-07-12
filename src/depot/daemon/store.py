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

    def open_chats(self) -> list[Chat]:
        return self._select("WHERE closed_at IS NULL")

    def all_chats(self) -> list[Chat]:
        return self._select("")

    def _select(self, where: str) -> list[Chat]:
        # `where` is internal-only literal text — never pass caller-controlled input.
        columns = ", ".join(field.name for field in fields(Chat))
        with self._connect() as conn:
            rows = conn.execute(f"SELECT {columns} FROM chats {where}").fetchall()
        return [Chat(*row) for row in rows]
