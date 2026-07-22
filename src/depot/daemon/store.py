"""Depot-local operational state (chats manifest) — never the Life OS ledger."""

from __future__ import annotations

import sqlite3
import uuid
from contextlib import closing, contextmanager
from dataclasses import dataclass, field, fields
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
CREATE TABLE IF NOT EXISTS workspaces (
  id TEXT PRIMARY KEY,
  project TEXT NOT NULL,
  name TEXT NOT NULL,
  repo_path TEXT,
  worktree_path TEXT,
  parent_workspace_id TEXT,
  parent_task_id TEXT,
  registered_at TEXT NOT NULL,
  initialized_at TEXT,
  set_aside_at TEXT,
  retired_at TEXT,
  setup_override TEXT
);
CREATE UNIQUE INDEX IF NOT EXISTS live_workspace_pair
  ON workspaces(project, name) WHERE retired_at IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS live_workspace_path
  ON workspaces(worktree_path) WHERE retired_at IS NULL AND worktree_path IS NOT NULL;
CREATE TABLE IF NOT EXISTS setup_runs (
  id TEXT PRIMARY KEY,
  workspace_id TEXT NOT NULL,
  command TEXT NOT NULL,
  status TEXT NOT NULL,
  log_path TEXT NOT NULL,
  started_at TEXT,
  finished_at TEXT,
  exit_code INTEGER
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
    workspace_id: str | None = field(default=None, compare=False)


@dataclass(frozen=True)
class Workspace:
    id: str
    project: str
    name: str
    repo_path: str | None
    worktree_path: str | None
    parent_workspace_id: str | None
    parent_task_id: str | None
    registered_at: str
    initialized_at: str | None
    set_aside_at: str | None
    retired_at: str | None
    setup_override: str | None


@dataclass(frozen=True)
class SetupRun:
    id: str
    workspace_id: str
    command: str
    status: str
    log_path: str
    started_at: str | None
    finished_at: str | None
    exit_code: int | None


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
        if "workspace_id" not in columns:
            conn.execute("ALTER TABLE chats ADD COLUMN workspace_id TEXT")
        pairs = conn.execute(
            "SELECT project, workspace, MIN(created_at) FROM chats"
            " WHERE workspace_id IS NULL GROUP BY project, workspace"
        ).fetchall()
        for project, name, registered_at in pairs:
            workspace_id = self._legacy_workspace_id(project, name)
            conn.execute(
                "INSERT OR IGNORE INTO workspaces"
                " (id, project, name, registered_at) VALUES (?, ?, ?, ?)",
                (workspace_id, project, name, registered_at),
            )
            conn.execute(
                "UPDATE chats SET workspace_id = ?"
                " WHERE project = ? AND workspace = ? AND workspace_id IS NULL",
                (workspace_id, project, name),
            )

    @staticmethod
    def _legacy_workspace_id(project: str, name: str) -> str:
        return str(uuid.uuid5(uuid.NAMESPACE_URL, f"depot:{project}:{name}"))

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        with closing(sqlite3.connect(self.path, timeout=5)) as conn, conn:
            conn.execute("PRAGMA busy_timeout = 5000")
            yield conn

    def add_chat(self, chat: Chat) -> None:
        with self._connect() as conn:
            workspace_id = chat.workspace_id or self._legacy_workspace_id(
                chat.project, chat.workspace
            )
            conn.execute(
                "INSERT OR IGNORE INTO workspaces"
                " (id, project, name, registered_at) VALUES (?, ?, ?, ?)",
                (workspace_id, chat.project, chat.workspace, chat.created_at),
            )
            registered = conn.execute(
                "SELECT project, name FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
            if registered != (chat.project, chat.workspace):
                raise ValueError(
                    f"workspace identity {workspace_id!r} does not belong to"
                    f" {chat.project!r}/{chat.workspace!r}"
                )
            conn.execute(
                "INSERT INTO chats"
                " (id, project, workspace, profile, tmux_session, created_at, closed_at, workspace_id)"
                " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    chat.id,
                    chat.project,
                    chat.workspace,
                    chat.profile,
                    chat.tmux_session,
                    chat.created_at,
                    chat.closed_at,
                    workspace_id,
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

    def get_workspace(self, workspace_id: str) -> Workspace | None:
        columns = ", ".join(field.name for field in fields(Workspace))
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {columns} FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
        return Workspace(*row) if row else None

    def workspace_for_pair(self, project: str, name: str) -> Workspace | None:
        columns = ", ".join(field.name for field in fields(Workspace))
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {columns} FROM workspaces"
                " WHERE project = ? AND name = ? AND retired_at IS NULL",
                (project, name),
            ).fetchone()
        return Workspace(*row) if row else None

    def workspace_for_path(self, worktree_path: str) -> Workspace | None:
        columns = ", ".join(field.name for field in fields(Workspace))
        target = Path(worktree_path).resolve()
        with self._connect() as conn:
            rows = conn.execute(
                f"SELECT {columns} FROM workspaces"
                " WHERE worktree_path IS NOT NULL AND retired_at IS NULL"
            ).fetchall()
        return next(
            (Workspace(*row) for row in rows if Path(row[4]).resolve() == target),
            None,
        )

    def ensure_legacy_workspace(
        self,
        *,
        project: str,
        name: str,
        repo_path: str | None,
        worktree_path: str | None,
        registered_at: str,
    ) -> Workspace:
        existing = self.workspace_for_pair(project, name)
        if existing is not None:
            return existing
        return self.ensure_workspace(
            workspace_id=self._legacy_workspace_id(project, name),
            project=project,
            name=name,
            repo_path=repo_path,
            worktree_path=worktree_path,
            registered_at=registered_at,
            initialized_at=None,
        )

    def ensure_workspace(
        self,
        *,
        workspace_id: str,
        project: str,
        name: str,
        repo_path: str | None,
        worktree_path: str | None,
        registered_at: str,
        initialized_at: str | None,
    ) -> Workspace:
        columns = ", ".join(field.name for field in fields(Workspace))
        with self._connect() as conn:
            existing = conn.execute(
                f"SELECT {columns} FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
            if existing is not None:
                workspace = Workspace(*existing)
                if (workspace.project, workspace.name) != (project, name):
                    raise ValueError(f"workspace identity {workspace_id!r} is already registered")
                if (
                    workspace.worktree_path is not None
                    and worktree_path is not None
                    and Path(workspace.worktree_path).resolve() != Path(worktree_path).resolve()
                ):
                    raise ValueError(
                        f"workspace identity {workspace_id!r} is registered to a different worktree"
                    )
                if (
                    workspace.repo_path is not None
                    and repo_path is not None
                    and Path(workspace.repo_path).resolve() != Path(repo_path).resolve()
                ):
                    raise ValueError(
                        f"workspace identity {workspace_id!r} is registered to a different repository"
                    )
                conn.execute(
                    "UPDATE workspaces SET"
                    " repo_path = COALESCE(repo_path, ?),"
                    " worktree_path = COALESCE(worktree_path, ?),"
                    " initialized_at = COALESCE(initialized_at, ?)"
                    " WHERE id = ?",
                    (repo_path, worktree_path, initialized_at, workspace_id),
                )
                row = conn.execute(
                    f"SELECT {columns} FROM workspaces WHERE id = ?", (workspace_id,)
                ).fetchone()
                return Workspace(*row)
            conflict = conn.execute(
                "SELECT id FROM workspaces WHERE project = ? AND name = ? AND retired_at IS NULL",
                (project, name),
            ).fetchone()
            if conflict is not None:
                raise ValueError(
                    f"workspace {project!r}/{name!r} is already registered as {conflict[0]!r}"
                )
            conn.execute(
                "INSERT INTO workspaces"
                " (id, project, name, repo_path, worktree_path, registered_at, initialized_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    workspace_id,
                    project,
                    name,
                    repo_path,
                    worktree_path,
                    registered_at,
                    initialized_at,
                ),
            )
            row = conn.execute(
                f"SELECT {columns} FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
        return Workspace(*row)

    def replace_workspace_identity(
        self,
        *,
        old_workspace_id: str,
        new_workspace_id: str,
        project: str,
        name: str,
        repo_path: str,
        worktree_path: str,
        registered_at: str,
        initialized_at: str,
        retired_at: str,
    ) -> Workspace:
        columns = ", ".join(field.name for field in fields(Workspace))
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            old = conn.execute(
                f"SELECT {columns} FROM workspaces"
                " WHERE id = ? AND project = ? AND name = ? AND retired_at IS NULL",
                (old_workspace_id, project, name),
            ).fetchone()
            if old is None:
                raise ValueError("stale workspace identity is no longer active")
            open_chat = conn.execute(
                "SELECT 1 FROM chats"
                " WHERE workspace_id = ? AND closed_at IS NULL AND trashed_at IS NULL LIMIT 1",
                (old_workspace_id,),
            ).fetchone()
            if open_chat is not None:
                raise ValueError("stale workspace identity still has open chats")
            running_setup = conn.execute(
                "SELECT 1 FROM setup_runs WHERE workspace_id = ? AND status = 'running' LIMIT 1",
                (old_workspace_id,),
            ).fetchone()
            if running_setup is not None:
                raise ValueError("stale workspace identity still has a running setup")
            if conn.execute(
                "SELECT 1 FROM workspaces WHERE id = ?", (new_workspace_id,)
            ).fetchone():
                raise ValueError("durable workspace identity is already registered")
            conn.execute(
                "UPDATE workspaces SET retired_at = ? WHERE id = ?",
                (retired_at, old_workspace_id),
            )
            conn.execute(
                "INSERT INTO workspaces"
                " (id, project, name, repo_path, worktree_path, registered_at, initialized_at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    new_workspace_id,
                    project,
                    name,
                    repo_path,
                    worktree_path,
                    registered_at,
                    initialized_at,
                ),
            )
            row = conn.execute(
                f"SELECT {columns} FROM workspaces WHERE id = ?", (new_workspace_id,)
            ).fetchone()
        return Workspace(*row)

    def relocate_workspace_identity(
        self,
        *,
        workspace_id: str,
        project: str,
        name: str,
        repo_path: str,
        worktree_path: str,
    ) -> Workspace:
        columns = ", ".join(field.name for field in fields(Workspace))
        with self._connect() as conn:
            conn.execute("BEGIN IMMEDIATE")
            current = conn.execute(
                f"SELECT {columns} FROM workspaces"
                " WHERE id = ? AND project = ? AND name = ? AND retired_at IS NULL",
                (workspace_id, project, name),
            ).fetchone()
            if current is None:
                raise ValueError("workspace identity is no longer active")
            open_chat = conn.execute(
                "SELECT 1 FROM chats"
                " WHERE workspace_id = ? AND closed_at IS NULL AND trashed_at IS NULL LIMIT 1",
                (workspace_id,),
            ).fetchone()
            if open_chat is not None:
                raise ValueError("workspace identity still has open chats")
            running_setup = conn.execute(
                "SELECT 1 FROM setup_runs WHERE workspace_id = ? AND status = 'running' LIMIT 1",
                (workspace_id,),
            ).fetchone()
            if running_setup is not None:
                raise ValueError("workspace identity still has a running setup")
            conn.execute(
                "UPDATE workspaces SET repo_path = ?, worktree_path = ? WHERE id = ?",
                (repo_path, worktree_path, workspace_id),
            )
            row = conn.execute(
                f"SELECT {columns} FROM workspaces WHERE id = ?", (workspace_id,)
            ).fetchone()
        return Workspace(*row)

    def start_setup_run(
        self,
        *,
        run_id: str,
        workspace_id: str,
        command: str,
        log_path: str,
        started_at: str,
    ) -> SetupRun:
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO setup_runs"
                " (id, workspace_id, command, status, log_path, started_at)"
                " VALUES (?, ?, ?, 'running', ?, ?)",
                (run_id, workspace_id, command, log_path, started_at),
            )
        return SetupRun(
            id=run_id,
            workspace_id=workspace_id,
            command=command,
            status="running",
            log_path=log_path,
            started_at=started_at,
            finished_at=None,
            exit_code=None,
        )

    def finish_setup_run(
        self,
        run_id: str,
        *,
        status: str,
        finished_at: str,
        exit_code: int,
    ) -> None:
        if status not in {"succeeded", "failed"}:
            raise ValueError(f"invalid setup status {status!r}")
        with self._connect() as conn:
            conn.execute(
                "UPDATE setup_runs SET status = ?, finished_at = ?, exit_code = ? WHERE id = ?",
                (status, finished_at, exit_code, run_id),
            )

    def latest_setup_run(self, workspace_id: str) -> SetupRun | None:
        columns = ", ".join(field.name for field in fields(SetupRun))
        with self._connect() as conn:
            row = conn.execute(
                f"SELECT {columns} FROM setup_runs"
                " WHERE workspace_id = ? ORDER BY rowid DESC LIMIT 1",
                (workspace_id,),
            ).fetchone()
        return SetupRun(*row) if row else None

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
