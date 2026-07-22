"""Read-only git worktree discovery and status."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from depot.config import Project
from depot.ports import seed_port

# Allowlist (not denylist): the worktree dir is `branch.split("/")[-1]`, so a hostile
# segment must never reach the filesystem. git's own ref check runs after these.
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


def validate_branch_name(worktree_root: Path, name: str) -> tuple[bool, str]:
    """Reject-at-boundary allowlist gate for a new-worktree branch name. Returns (ok, reason)."""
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


def setup_env(project: Project, workspace_name: str) -> dict[str, str]:
    """The harness-travel env contract — what puts `.claude/` into a fresh worktree."""
    return {
        **os.environ,
        "DEPOT_ROOT_PATH": str(project.repo),
        "DEPOT_WORKSPACE_NAME": workspace_name,
    }


def add_worktree(project: Project, branch: str, *, base: str = "origin/main") -> tuple[bool, str]:
    """`git worktree add` only — no setup. The daemon streams setup separately, off-loop."""
    target = project.worktree_root / branch.split("/")[-1]
    if target.exists():
        return False, f"{target} already exists"
    fetch = subprocess.run(
        ["git", "-C", str(project.repo), "fetch", "origin", "--prune"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    if fetch.returncode != 0:
        return False, fetch.stderr.strip()
    resolved = subprocess.run(
        ["git", "-C", str(project.repo), "rev-parse", "--verify", f"{base}^{{commit}}"],
        capture_output=True,
        text=True,
        timeout=10,
    )
    if resolved.returncode != 0:
        return False, f"cannot resolve committed workspace base {base!r}"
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
        return False, add.stderr.strip()
    return True, add.stdout.strip()


def create_worktree(project: Project, branch: str) -> tuple[bool, str]:
    """git worktree add + run the project's setup_cmd (buffered). Returns (ok, output)."""
    ok, output = add_worktree(project, branch)
    if not ok:
        return False, output

    if project.setup_cmd:
        target = project.worktree_root / branch.split("/")[-1]
        setup = subprocess.run(
            project.setup_cmd,
            cwd=target,
            shell=True,
            capture_output=True,
            text=True,
            timeout=600,
            env=setup_env(project, target.name),
        )
        output += "\n" + setup.stdout.strip()
        if setup.returncode != 0:
            return False, output + "\n" + setup.stderr.strip()

    return True, output


def run_archive_hook(project: Project, worktree: Worktree) -> tuple[bool, str]:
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
                # The seed is what start() exported unless that port was busy at
                # launch — archive scripts scope cleanup (e.g. pkill a tunnel) by it.
                "DEPOT_PORT": str(seed_port(project.name, worktree.name)),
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


def remove_worktree(project: Project, worktree: Worktree) -> tuple[bool, str]:
    ok, message = run_archive_hook(project, worktree)
    if not ok:
        return False, message
    return force_remove_worktree(project, worktree)
