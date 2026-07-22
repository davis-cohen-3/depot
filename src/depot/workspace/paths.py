from __future__ import annotations

import subprocess
from pathlib import Path

from depot.workspace.errors import WorkspaceError

_IGNORE_BLOCK = "# Depot workspace memory\n.workspace/\n"


def git_worktree_root(path: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(path), "rev-parse", "--show-toplevel"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode != 0:
        raise WorkspaceError("not_a_worktree", f"{path} is not inside a Git worktree", str(path))
    return Path(result.stdout.strip()).resolve()


def git_common_dir(root: Path) -> Path:
    result = subprocess.run(
        ["git", "-C", str(root), "rev-parse", "--git-common-dir"],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if result.returncode != 0:
        raise WorkspaceError("not_a_worktree", f"{root} is not a Git worktree", str(root))
    common = Path(result.stdout.strip())
    return common.resolve() if common.is_absolute() else (root / common).resolve()


def ensure_memory_ignored(root: Path) -> None:
    exclude = git_common_dir(root) / "info" / "exclude"
    exclude.parent.mkdir(parents=True, exist_ok=True)
    existing = exclude.read_text() if exclude.exists() else ""
    if ".workspace/" in existing.splitlines():
        return
    prefix = "" if not existing or existing.endswith("\n") else "\n"
    with exclude.open("a", encoding="utf-8") as stream:
        stream.write(f"{prefix}{_IGNORE_BLOCK}")
