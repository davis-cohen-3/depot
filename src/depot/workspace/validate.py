from __future__ import annotations

import re
from pathlib import Path

from depot.workspace.codec import parse_workspace
from depot.workspace.errors import WorkspaceError
from depot.workspace.models import ValidationIssue, ValidationReport
from depot.workspace.paths import git_worktree_root

_DIRECTORIES = {"scoping", "spec", "history", "artifacts"}
_FILES = {
    "workspace.md",
    "scoping/brief.md",
    "scoping/thoughts.md",
    "scoping/research.md",
    "spec/requirements.md",
    "spec/design.md",
    "spec/plan.md",
}
_HISTORY = re.compile(
    r"history/\d{8}T\d{6}\.\d{6}Z-(checkpoint|decision|handoff)-[0-9a-f-]{36}\.md"
)


def _allowed(path: Path) -> bool:
    value = path.as_posix()
    if value in _DIRECTORIES or value in _FILES:
        return True
    if _HISTORY.fullmatch(value):
        return True
    return path.parent.as_posix() == "artifacts" and len(path.parts) == 2


def validate_workspace(root: Path) -> ValidationReport:
    worktree = git_worktree_root(root)
    memory = worktree / ".workspace"
    issues = []
    map_path = memory / "workspace.md"
    if memory.is_symlink():
        return ValidationReport(
            issues=(
                ValidationIssue(
                    code="symlink_not_allowed",
                    message="workspace memory root cannot be a symlink",
                    path=".workspace",
                ),
            )
        )
    if not map_path.exists():
        issues.append(
            ValidationIssue(
                code="workspace_missing",
                message="workspace map is missing",
                path=".workspace/workspace.md",
            )
        )
    elif not map_path.is_symlink():
        try:
            parse_workspace(map_path.read_text(encoding="utf-8"))
        except WorkspaceError as error:
            issues.append(
                ValidationIssue(
                    code=error.code,
                    message=error.message,
                    path=".workspace/workspace.md",
                )
            )
    for path in sorted(memory.rglob("*")):
        relative = path.relative_to(memory)
        if path.is_symlink():
            issues.append(
                ValidationIssue(
                    code="symlink_not_allowed",
                    message=f"workspace symlink is not allowed: {relative}",
                    path=f".workspace/{relative.as_posix()}",
                )
            )
        elif not _allowed(relative):
            issues.append(
                ValidationIssue(
                    code="unknown_path",
                    message=f"unknown workspace path: {relative}",
                    path=f".workspace/{relative.as_posix()}",
                )
            )
    return ValidationReport(issues=tuple(issues))
