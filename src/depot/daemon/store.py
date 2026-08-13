"""Minimal operational SQLite state for Depot sessions.

Git and tagged tmux sessions are the live sources of truth. SQLite only keeps the stable
metadata that those systems cannot reconstruct reliably. The legacy ``chats`` table remains the
physical migration substrate so an existing local database opens safely; semantic tables and
columns are never part of the new read/write path.
"""

from __future__ import annotations

import sqlite3
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator, cast

from depot.config import SessionKind

_SCHEMA = """
CREATE TABLE IF NOT EXISTS chats (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  workspace TEXT NOT NULL,
  profile TEXT NOT NULL,
  tmux_session TEXT NOT NULL,
  created_at TEXT NOT NULL,
  closed_at TEXT,
  provider TEXT,
  kind TEXT,
  last_seen_at TEXT
);
CREATE TABLE IF NOT EXISTS dev_ports (
  project TEXT NOT NULL,
  worktree TEXT NOT NULL,
  port INTEGER NOT NULL,
  recorded_at TEXT NOT NULL,
  PRIMARY KEY (project, worktree)
);
"""


@dataclass(frozen=True)
class Session:
    id: str
    project: str
    worktree: str
    tmux_session: str
    launcher: str
    provider: str | None
    kind: SessionKind
    created_at: str
    closed_at: str | None
    last_seen_at: str | None


class Store:
    def __init__(self, path: Path) -> None:
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(_SCHEMA)
            self._migrate(conn)

    def _migrate(self, conn: sqlite3.Connection) -> None:
        columns = {row[1] for row in conn.execute("PRAGMA table_info(chats)")}
        for name in ("provider", "kind", "last_seen_at"):
            if name not in columns:
                conn.execute(f"ALTER TABLE chats ADD COLUMN {name} TEXT")

        # A pre-reset row is a legacy chat. Convert only its operational discriminator in place;
        # leave any old workspace identity/retirement tables untouched and unread.
        conn.execute("UPDATE chats SET kind = 'agent' WHERE kind IS NULL")

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=5)) as conn, conn:
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn

    @staticmethod
    def _columns() -> str:
        # ``workspace`` and ``profile`` are legacy physical column names. They are mapped to the
        # provider-neutral Session fields at this boundary and have no semantic behavior.
        return (
            "id, project, workspace, tmux_session, profile, provider, kind, "
            "created_at, closed_at, last_seen_at"
        )

    @staticmethod
    def _from_row(row: tuple[object, ...]) -> Session:
        return Session(
            id=str(row[0]),
            project=str(row[1]),
            worktree=str(row[2]),
            tmux_session=str(row[3]),
            launcher=str(row[4]),
            provider=str(row[5]) if row[5] is not None else None,
            # Every read filters `kind IN ('agent','terminal')` and add_session rejects anything
            # else, so the column cannot reach this constructor holding another value.
            kind=cast(SessionKind, str(row[6])),
            created_at=str(row[7]),
            closed_at=str(row[8]) if row[8] is not None else None,
            last_seen_at=str(row[9]) if row[9] is not None else None,
        )

    def add_session(self, session: Session) -> None:
        if session.kind not in {"agent", "terminal"}:
            raise ValueError(f"invalid session kind {session.kind!r}")
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO chats"
                " (id, project, workspace, profile, tmux_session, created_at, closed_at,"
                " provider, kind, last_seen_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    session.id,
                    session.project,
                    session.worktree,
                    session.launcher,
                    session.tmux_session,
                    session.created_at,
                    session.closed_at,
                    session.provider,
                    session.kind,
                    session.last_seen_at,
                ),
            )

    def get_session(self, session_id: str) -> Session | None:
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {self._columns()} FROM chats WHERE id = ? AND kind IN ('agent', 'terminal')",
                (session_id,),
            ).fetchone()
        return self._from_row(row) if row else None

    def open_sessions(self) -> list[Session]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {self._columns()} FROM chats"
                " WHERE closed_at IS NULL AND kind IN ('agent', 'terminal')"
                " ORDER BY created_at, id"
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def all_sessions(self) -> list[Session]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {self._columns()} FROM chats"
                " WHERE kind IN ('agent', 'terminal') ORDER BY created_at, id"
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def sessions_for(self, project: str, worktree: str) -> list[Session]:
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {self._columns()} FROM chats"
                " WHERE project = ? AND workspace = ? AND kind IN ('agent', 'terminal')"
                " ORDER BY created_at, id",
                (project, worktree),
            ).fetchall()
        return [self._from_row(row) for row in rows]

    def touch_session(self, session_id: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE chats SET last_seen_at = ? WHERE id = ? AND kind IN ('agent', 'terminal')",
                (at, session_id),
            )

    def close_session(self, session_id: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE chats SET closed_at = ?, last_seen_at = ?"
                " WHERE id = ? AND kind IN ('agent', 'terminal')",
                (at, at, session_id),
            )

    def reopen_session(self, session_id: str, tmux_session: str, at: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE chats SET closed_at = NULL, tmux_session = ?, last_seen_at = ?"
                " WHERE id = ? AND kind IN ('agent', 'terminal')",
                (tmux_session, at, session_id),
            )

    def record_dev_port(self, project: str, worktree: str, port: int, at: str) -> None:
        """Last port a dev server actually bound for this worktree — the seed only when free.

        Read back at trash time so archive_cmd can scope cleanup by the real port instead of
        re-deriving a seed the run may never have used."""
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO dev_ports (project, worktree, port, recorded_at)"
                " VALUES (?, ?, ?, ?)"
                " ON CONFLICT (project, worktree) DO UPDATE SET"
                " port = excluded.port, recorded_at = excluded.recorded_at",
                (project, worktree, port, at),
            )

    def last_dev_port(self, project: str, worktree: str) -> int | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT port FROM dev_ports WHERE project = ? AND worktree = ?",
                (project, worktree),
            ).fetchone()
        return int(row[0]) if row else None

    def delete_dev_port(self, project: str, worktree: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM dev_ports WHERE project = ? AND worktree = ?", (project, worktree)
            )

    def delete_sessions_for(self, project: str, worktree: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "DELETE FROM chats WHERE project = ? AND workspace = ?"
                " AND kind IN ('agent', 'terminal')",
                (project, worktree),
            )
