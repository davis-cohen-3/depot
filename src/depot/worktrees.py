"""Read-only git worktree discovery and status."""

from __future__ import annotations

import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from depot.config import Project
from depot.ports import seed_port


@dataclass(frozen=True)
class Worktree:
    project: str
    name: str
    path: Path
    branch: str
    dirty: bool
    ahead: int
    behind: int


def _run(args: list[str], cwd: Path) -> str:
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=10)
    return result.stdout.strip() if result.returncode == 0 else ""


def _status(path: Path) -> Worktree | None:
    branch = _run(["git", "rev-parse", "--abbrev-ref", "HEAD"], path)
    if not branch:
        return None  # not a git worktree

    dirty = bool(_run(["git", "status", "--porcelain"], path))

    ahead, behind = 0, 0
    upstream = _run(["git", "rev-parse", "--abbrev-ref", "@{u}"], path)
    if upstream:
        counts = _run(["git", "rev-list", "--left-right", "--count", "@{u}...HEAD"], path)
        if counts:
            behind_str, ahead_str = counts.split()
            ahead, behind = int(ahead_str), int(behind_str)

    return Worktree(
        project="",  # filled in by caller
        name=path.name,
        path=path,
        branch=branch,
        dirty=dirty,
        ahead=ahead,
        behind=behind,
    )


def discover(project: Project) -> list[Worktree]:
    if not project.worktree_root.exists():
        return []
    out = []
    for entry in sorted(project.worktree_root.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        wt = _status(entry)
        if wt is not None:
            out.append(
                Worktree(
                    project=project.name,
                    name=wt.name,
                    path=wt.path,
                    branch=wt.branch,
                    dirty=wt.dirty,
                    ahead=wt.ahead,
                    behind=wt.behind,
                )
            )
    return out


def create_worktree(project: Project, branch: str) -> tuple[bool, str]:
    """git worktree add + run the project's setup_cmd. Returns (ok, output)."""
    target = project.worktree_root / branch.split("/")[-1]
    if target.exists():
        return False, f"{target} already exists"

    add = subprocess.run(
        ["git", "-C", str(project.repo), "worktree", "add", str(target), "-b", branch],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if add.returncode != 0:
        return False, add.stderr.strip()

    output = add.stdout.strip()
    if project.setup_cmd:
        setup = subprocess.run(
            project.setup_cmd,
            cwd=target,
            shell=True,
            capture_output=True,
            text=True,
            timeout=600,
            env={
                **os.environ,
                "DEPOT_ROOT_PATH": str(project.repo),
                "DEPOT_WORKSPACE_NAME": target.name,
            },
        )
        output += "\n" + setup.stdout.strip()
        if setup.returncode != 0:
            return False, output + "\n" + setup.stderr.strip()

    return True, output


def remove_worktree(project: Project, worktree: Worktree) -> tuple[bool, str]:
    if project.archive_cmd:
        subprocess.run(
            project.archive_cmd,
            cwd=worktree.path,
            shell=True,
            capture_output=True,
            text=True,
            timeout=120,
            env={
                **os.environ,
                "DEPOT_ROOT_PATH": str(project.repo),
                "DEPOT_WORKSPACE_NAME": worktree.name,
                # The seed is what start() exported unless that port was busy at
                # launch — archive scripts scope cleanup (e.g. pkill a tunnel) by it.
                "DEPOT_PORT": str(seed_port(project.name, worktree.name)),
            },
        )
    result = subprocess.run(
        ["git", "-C", str(project.repo), "worktree", "remove", str(worktree.path), "--force"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.returncode == 0, (result.stdout + result.stderr).strip()
