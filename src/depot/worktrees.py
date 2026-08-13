"""Git worktree discovery and guarded lifecycle operations (setup/archive hooks)."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from depot.config import Project
from depot.ports import seed_port

_NAME_RE = re.compile(r"[A-Za-z0-9._/-]+")
_SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]+")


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
        return None
    dirty = bool(_run(["git", "status", "--porcelain"], path))
    ahead, behind = 0, 0
    upstream = _run(["git", "rev-parse", "--abbrev-ref", "@{u}"], path)
    if upstream:
        counts = _run(["git", "rev-list", "--left-right", "--count", "@{u}...HEAD"], path)
        if counts:
            behind_str, ahead_str = counts.split()
            ahead, behind = int(ahead_str), int(behind_str)
    return Worktree(
        project="",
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
    result: list[Worktree] = []
    for entry in sorted(project.worktree_root.iterdir()):
        if not entry.is_dir() or entry.is_symlink():
            continue
        worktree = _status(entry)
        if worktree is not None:
            result.append(
                Worktree(
                    project=project.name,
                    name=worktree.name,
                    path=worktree.path,
                    branch=worktree.branch,
                    dirty=worktree.dirty,
                    ahead=worktree.ahead,
                    behind=worktree.behind,
                )
            )
    return result


def validate_branch_name(worktree_root: Path, name: str) -> tuple[bool, str]:
    """Validate a branch and its derived worktree directory before invoking Git."""
    if not name:
        return False, "branch name is empty"
    if name.startswith("-"):
        return False, "branch name may not start with '-'"
    if not _NAME_RE.fullmatch(name):
        return False, "branch name has illegal characters"
    segment = name.split("/")[-1]
    if segment in (".", ".."):
        return False, f"branch directory segment {segment!r} is not allowed"
    if segment.startswith("-"):
        return False, f"branch directory segment {segment!r} may not start with '-'"
    if not _SEGMENT_RE.fullmatch(segment):
        return False, f"branch directory segment {segment!r} has illegal characters"
    if (worktree_root / segment).resolve().parent != worktree_root.resolve():
        return False, "branch would escape the worktree root"
    check = subprocess.run(
        ["git", "check-ref-format", "--branch", name],
        capture_output=True,
        text=True,
        timeout=5,
    )
    if check.returncode != 0:
        return False, f"{name!r} is not a valid git branch name"
    return True, ""


def add_worktree(project: Project, branch: str, *, base: str = "origin/main") -> tuple[bool, str]:
    """Create a Git worktree only; no setup, harness, or workspace files are touched."""
    target = project.worktree_root / branch.split("/")[-1]
    if target.exists():
        return False, f"{target} already exists"
    fetch = subprocess.run(
        ["git", "-C", str(project.repo), "fetch", "origin", "--prune"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if fetch.returncode != 0 and base.startswith("origin/"):
        return False, fetch.stderr.strip() or "could not fetch origin"
    resolved = subprocess.run(
        ["git", "-C", str(project.repo), "rev-parse", "--verify", f"{base}^{{commit}}"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if resolved.returncode != 0:
        return False, f"cannot resolve committed worktree base {base!r}"
    commit = resolved.stdout.strip()
    add = subprocess.run(
        [
            "git",
            "-C",
            str(project.repo),
            "worktree",
            "add",
            str(target),
            "-b",
            branch,
            commit,
        ],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if add.returncode != 0:
        return False, add.stderr.strip() or add.stdout.strip()
    return True, add.stdout.strip()


def setup_env(project: Project, workspace_name: str) -> dict[str, str]:
    """The lifecycle-hook env contract shared by setup and archive scripts."""
    return {
        **os.environ,
        "DEPOT_ROOT_PATH": str(project.repo),
        "DEPOT_WORKSPACE_NAME": workspace_name,
    }


def create_worktree(
    project: Project, branch: str, *, base: str = "origin/main"
) -> tuple[bool, str]:
    """git worktree add + the project's setup_cmd (buffered). Returns (ok, output)."""
    ok, output = add_worktree(project, branch, base=base)
    if not ok:
        return False, output
    if project.setup_cmd:
        target = project.worktree_root / branch.split("/")[-1]
        try:
            setup = subprocess.run(
                project.setup_cmd,
                cwd=target,
                shell=True,
                capture_output=True,
                text=True,
                timeout=600,
                env=setup_env(project, target.name),
            )
        except subprocess.TimeoutExpired:
            return False, output + "\nsetup_cmd timed out after 600s"
        output = (output + "\n" + setup.stdout.strip()).strip()
        if setup.returncode != 0:
            return False, output + "\n" + setup.stderr.strip()
    return True, output


def run_archive_hook(
    project: Project, worktree: Worktree, *, dev_port: int | None = None
) -> tuple[bool, str]:
    """The pre-trash save hook. A nonzero exit OR timeout means ABORT (don't remove) — the
    tuned hotspot: a failed save must never silently precede an irreversible force-remove."""
    if not project.archive_cmd:
        return True, ""
    try:
        archive = subprocess.run(
            project.archive_cmd,
            cwd=worktree.path,
            shell=True,
            capture_output=True,
            text=True,
            timeout=120,
            env={
                **setup_env(project, worktree.name),
                # The recorded port is what the last dev run actually bound; the seed is
                # the fallback when no run was recorded. Archive scripts scope cleanup
                # (e.g. pkill a tunnel) by it.
                "DEPOT_PORT": str(
                    dev_port if dev_port is not None else seed_port(project.name, worktree.name)
                ),
            },
        )
    except subprocess.TimeoutExpired:
        return False, "archive_cmd timed out — aborted before removal"
    if archive.returncode != 0:
        detail = (archive.stdout + archive.stderr).strip()
        return False, f"archive_cmd failed (rc {archive.returncode}): {detail}"
    return True, ""


def force_remove_worktree(project: Project, worktree: Worktree) -> tuple[bool, str]:
    result = subprocess.run(
        ["git", "-C", str(project.repo), "worktree", "remove", str(worktree.path), "--force"],
        capture_output=True,
        text=True,
        timeout=30,
    )
    return result.returncode == 0, (result.stdout + result.stderr).strip()


def remove_worktree(
    project: Project, worktree: Worktree, *, dev_port: int | None = None
) -> tuple[bool, str]:
    """Archive hook first; force-remove only after it succeeds."""
    ok, message = run_archive_hook(project, worktree, dev_port=dev_port)
    if not ok:
        return False, message
    return force_remove_worktree(project, worktree)
