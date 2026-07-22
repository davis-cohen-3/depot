from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class WorkspaceMap:
    schema: int
    workspace_id: str
    state: str
    created_at: str
    updated_at: str
    title: str
    objective: str
    active_documents: tuple[str, ...]
    current_position: str
    next_milestone: str
    blockers: tuple[str, ...]
    recent_records: tuple[str, ...]


@dataclass(frozen=True)
class ValidationIssue:
    code: str
    message: str
    path: str


@dataclass(frozen=True)
class ValidationReport:
    issues: tuple[ValidationIssue, ...]

    @property
    def valid(self) -> bool:
        return not self.issues


@dataclass(frozen=True)
class Orientation:
    workspace_id: str
    updated_at: str
    title: str
    objective: str
    state: str
    current_position: str
    next_milestone: str
    blockers: tuple[str, ...]
    active_documents: tuple[str, ...]
    recent_records: tuple[str, ...]
    handoff: str | None


@dataclass(frozen=True)
class CheckpointResult:
    record_id: str
    path: str
    updated_at: str


@dataclass(frozen=True)
class HistoryEntry:
    record_id: str
    record_type: str
    created_at: str
    path: str


@dataclass(frozen=True)
class HistoryRecord:
    entry: HistoryEntry
    content: str


@dataclass(frozen=True)
class WorkspaceRegistration:
    workspace_id: str
    project: str
    name: str
    repo_path: str
    worktree_path: str
    registered_at: str
    initialized_at: str
