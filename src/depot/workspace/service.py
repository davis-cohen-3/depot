from __future__ import annotations

from collections.abc import Callable
from contextlib import suppress
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
import re
from typing import Protocol

from depot.workspace.codec import parse_workspace, render_checkpoint, render_workspace
from depot.workspace.errors import WorkspaceError
from depot.workspace.models import (
    CheckpointResult,
    HistoryEntry,
    HistoryRecord,
    Orientation,
    ValidationReport,
    WorkspaceMap,
    WorkspaceRegistration,
)
from depot.workspace.paths import ensure_memory_ignored, git_common_dir, git_worktree_root
from depot.workspace.transactions import atomic_write, exclusive_write, workspace_lock
from depot.workspace.validate import validate_workspace


_HISTORY_FILENAME = re.compile(
    r"(?P<timestamp>\d{8}T\d{6}\.\d{6}Z)-"
    r"(?P<record_type>checkpoint|decision|handoff)-"
    r"(?P<record_id>[0-9a-f-]{36})\.md"
)


class RegisteredWorkspace(Protocol):
    id: str
    project: str
    name: str
    repo_path: str | None
    worktree_path: str | None
    registered_at: str
    initialized_at: str | None


class WorkspaceRegistry(Protocol):
    def workspace_for_path(self, worktree_path: str) -> RegisteredWorkspace | None: ...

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
    ) -> RegisteredWorkspace: ...


class WorkspaceService:
    def __init__(
        self,
        *,
        state_dir: Path,
        clock: Callable[[], datetime],
        id_factory: Callable[[], str],
        registry: WorkspaceRegistry | None = None,
    ) -> None:
        self.state_dir = state_dir
        self.clock = clock
        self.id_factory = id_factory
        self.registry = registry

    def initialize(self, *, root: Path, title: str, objective: str) -> WorkspaceMap:
        worktree = git_worktree_root(root)
        now = self.clock().astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.%fZ")
        registered = self.registry.workspace_for_path(str(worktree)) if self.registry else None
        workspace = WorkspaceMap(
            schema=1,
            workspace_id=registered.id if registered is not None else self.id_factory(),
            state="active",
            created_at=now,
            updated_at=now,
            title=title,
            objective=objective,
            active_documents=(),
            current_position="Workspace initialized.",
            next_milestone="Choose the next unit of work.",
            blockers=(),
            recent_records=(),
        )
        memory = worktree / ".workspace"
        try:
            memory.mkdir()
        except FileExistsError as error:
            raise WorkspaceError(
                "workspace_already_exists",
                f"workspace memory already exists at {memory}",
                str(memory),
            ) from error
        with (memory / "workspace.md").open("x", encoding="utf-8") as stream:
            stream.write(render_workspace(workspace))
        ensure_memory_ignored(worktree)
        if registered is not None:
            self.registry.ensure_workspace(
                workspace_id=registered.id,
                project=registered.project,
                name=registered.name,
                repo_path=registered.repo_path,
                worktree_path=str(worktree),
                registered_at=registered.registered_at,
                initialized_at=now,
            )
        return workspace

    def orient(self, *, root: Path) -> Orientation:
        worktree = git_worktree_root(root)
        map_path = worktree / ".workspace" / "workspace.md"
        if not map_path.is_file():
            raise WorkspaceError(
                "workspace_not_initialized",
                f"workspace memory is not initialized at {worktree}",
                str(map_path),
            )
        workspace = parse_workspace(map_path.read_text(encoding="utf-8"))
        return Orientation(
            workspace_id=workspace.workspace_id,
            updated_at=workspace.updated_at,
            title=workspace.title,
            objective=workspace.objective,
            state=workspace.state,
            current_position=workspace.current_position,
            next_milestone=workspace.next_milestone,
            blockers=workspace.blockers,
            active_documents=workspace.active_documents,
            recent_records=workspace.recent_records,
            handoff=None,
        )

    def validate(self, *, root: Path) -> ValidationReport:
        return validate_workspace(root)

    def register(self, *, root: Path, project: str, name: str) -> WorkspaceRegistration:
        worktree = git_worktree_root(root)
        map_path = worktree / ".workspace" / "workspace.md"
        if not map_path.is_file():
            raise WorkspaceError(
                "workspace_not_initialized",
                f"workspace memory is not initialized at {worktree}",
                str(map_path),
            )
        workspace = parse_workspace(map_path.read_text(encoding="utf-8"))
        validation = validate_workspace(worktree)
        if not validation.valid:
            raise WorkspaceError(
                "workspace_invalid",
                "workspace memory must validate before registration",
                str(worktree / ".workspace"),
                {"issues": [issue.code for issue in validation.issues]},
            )
        if self.registry is None:
            raise WorkspaceError(
                "registry_unavailable",
                "operational workspace registry is unavailable",
            )
        repo_path = git_common_dir(worktree).parent
        try:
            registered = self.registry.ensure_workspace(
                workspace_id=workspace.workspace_id,
                project=project,
                name=name,
                repo_path=str(repo_path),
                worktree_path=str(worktree),
                registered_at=workspace.created_at,
                initialized_at=workspace.created_at,
            )
        except ValueError as error:
            raise WorkspaceError(
                "workspace_registration_conflict",
                str(error),
                str(map_path),
            ) from error
        return WorkspaceRegistration(
            workspace_id=registered.id,
            project=registered.project,
            name=registered.name,
            repo_path=registered.repo_path or str(repo_path),
            worktree_path=registered.worktree_path or str(worktree),
            registered_at=registered.registered_at,
            initialized_at=registered.initialized_at or workspace.created_at,
        )

    def history_list(
        self,
        *,
        root: Path,
        record_type: str | None = None,
        limit: int = 20,
    ) -> tuple[HistoryEntry, ...]:
        worktree = git_worktree_root(root)
        history = worktree / ".workspace" / "history"
        entries: list[HistoryEntry] = []
        if not history.is_dir():
            return ()
        for path in sorted(history.iterdir(), reverse=True):
            match = _HISTORY_FILENAME.fullmatch(path.name)
            if match is None or not path.is_file():
                continue
            if record_type is not None and match["record_type"] != record_type:
                continue
            timestamp = datetime.strptime(match["timestamp"], "%Y%m%dT%H%M%S.%fZ").replace(
                tzinfo=timezone.utc
            )
            entries.append(
                HistoryEntry(
                    record_id=match["record_id"],
                    record_type=match["record_type"],
                    created_at=timestamp.strftime("%Y-%m-%dT%H:%M:%S.%fZ"),
                    path=f"history/{path.name}",
                )
            )
            if len(entries) == limit:
                break
        return tuple(entries)

    def history_show(self, *, root: Path, record_id: str) -> HistoryRecord:
        worktree = git_worktree_root(root)
        matches = [
            entry
            for entry in self.history_list(root=worktree, limit=10_000)
            if entry.record_id == record_id
        ]
        if len(matches) != 1:
            raise WorkspaceError(
                "history_not_found",
                f"workspace history record not found: {record_id}",
                str(worktree / ".workspace" / "history"),
            )
        entry = matches[0]
        content = (worktree / ".workspace" / entry.path).read_text(encoding="utf-8")
        return HistoryRecord(entry=entry, content=content)

    def checkpoint(
        self,
        *,
        root: Path,
        expected_updated_at: str,
        author: str,
        progress: str,
        current_position: str | None = None,
        next_milestone: str | None = None,
        blockers: tuple[str, ...] | None = None,
        related: tuple[str, ...] = (),
    ) -> CheckpointResult:
        worktree = git_worktree_root(root)
        map_path = worktree / ".workspace" / "workspace.md"
        initial = parse_workspace(map_path.read_text(encoding="utf-8"))
        with workspace_lock(self.state_dir, initial.workspace_id):
            workspace = parse_workspace(map_path.read_text(encoding="utf-8"))
            if workspace.updated_at != expected_updated_at:
                raise WorkspaceError(
                    "workspace_changed",
                    "workspace changed after this chat oriented",
                    str(map_path),
                    {"expected": expected_updated_at, "actual": workspace.updated_at},
                )
            progress = progress.strip()
            if not progress:
                raise WorkspaceError(
                    "checkpoint_noop",
                    "checkpoint requires nonempty material progress",
                    str(map_path),
                )
            now = self.clock().astimezone(timezone.utc)
            updated_at = now.strftime("%Y-%m-%dT%H:%M:%S.%fZ")
            record_id = self.id_factory()
            filename = f"{now.strftime('%Y%m%dT%H%M%S.%fZ')}-checkpoint-{record_id}.md"
            relative = f"history/{filename}"
            resulting_position = current_position or workspace.current_position
            resulting_milestone = next_milestone or workspace.next_milestone
            resulting_blockers = workspace.blockers if blockers is None else blockers
            record_text = render_checkpoint(
                author=author,
                progress=progress,
                current_position=resulting_position,
                next_milestone=resulting_milestone,
                blockers=resulting_blockers,
                related=related,
            )
            updated = replace(
                workspace,
                updated_at=updated_at,
                current_position=resulting_position,
                next_milestone=resulting_milestone,
                blockers=resulting_blockers,
                recent_records=(relative, *workspace.recent_records[:9]),
            )
            record_path = worktree / ".workspace" / relative
            exclusive_write(record_path, record_text)
            try:
                atomic_write(map_path, render_workspace(updated))
            except Exception:
                record_path.unlink()
                with suppress(OSError):
                    record_path.parent.rmdir()
                raise
        return CheckpointResult(record_id=record_id, path=relative, updated_at=updated_at)
