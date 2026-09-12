"""Git worktree discovery and guarded lifecycle operations (setup/archive hooks)."""

from __future__ import annotations

import os
import re
import subprocess
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

from depot.config import Project
from depot.ports import seed_port

_NAME_RE = re.compile(r"[A-Za-z0-9._/-]+")
_SEGMENT_RE = re.compile(r"[A-Za-z0-9._-]+")
# A bound on the stat work one worktree can cost the tree. It truncates by path order, not by
# recency (git sorts status output by path), so a worktree with more than this many dirty paths
# can read older than it is. That only ever affects a worktree git already called dirty, and the
# trash route refuses those on its own, so the error cannot reach the destructive path.
_TOUCHED_PATH_LIMIT = 500


@dataclass(frozen=True)
class Worktree:
    project: str
    name: str
    path: Path
    branch: str
    dirty: bool
    ahead: int
    behind: int
    touched_at: str


def _run(args: list[str], cwd: Path) -> str:
    result = subprocess.run(
        args,
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        # `core.quotePath=false` below puts raw bytes in the output; a filename that is not
        # valid UTF-8 must cost one skipped mtime, not an exception out of `discover`'s pool.
        errors="replace",
        timeout=10,
    )
    return result.stdout.strip() if result.returncode == 0 else ""


def parse_status_branch(text: str) -> tuple[str, bool, int, int] | None:
    """`(branch, dirty, ahead, behind)` from `git status --porcelain=v1 --branch` output.

    One git invocation replaces the four this used to need, which is the whole cost of the
    tree: the header line carries branch and tracking state, and any further line means dirty.
    """
    lines = text.splitlines()
    if not lines or not lines[0].startswith("## "):
        return None
    header = lines[0][3:]
    dirty = any(line.strip() for line in lines[1:])
    if header == "HEAD (no branch)":
        return "HEAD", dirty, 0, 0
    unborn = header.startswith("No commits yet on ")
    if unborn:
        # An unborn branch reports no counts, but it still prints "...<upstream> [gone]" when
        # the tracking config was set by hand — so the suffix must be stripped here too.
        header = header[len("No commits yet on ") :]
    tracking, _, counts = header.partition(" [")
    branch = tracking.split("...", 1)[0]
    if unborn:
        return branch, dirty, 0, 0
    ahead, behind = 0, 0
    for entry in counts.rstrip("]").split(", "):
        name, _, value = entry.partition(" ")
        if not value.isdigit():
            continue
        if name == "ahead":
            ahead = int(value)
        elif name == "behind":
            behind = int(value)
    return branch, dirty, ahead, behind


def status_paths(text: str) -> list[str]:
    """Every worktree-relative path `git status --porcelain=v1` named, renames as the new name.

    Kept apart from `parse_status_branch` rather than widening its tuple: that function answers
    "what branch, how dirty" for every row, and this one only feeds the staleness clock. Lines
    are `XY path`, or `XY old -> new` for a rename or copy. Deleted paths come back too — they
    simply fail to stat, which is the same outcome as skipping them here.
    """
    paths: list[str] = []
    for line in text.splitlines():
        if line.startswith("## ") or len(line) < 4:
            continue
        _, _, rename = line[3:].partition(" -> ")
        paths.append(rename or line[3:])
    return paths


def _mtime(path: Path) -> float | None:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _touched_at(path: Path, status_text: str) -> str:
    """When this worktree last saw work: the newer of HEAD's commit time and the mtimes of the
    paths `git status` just listed.

    Neither half is enough alone. Most worktrees on a real registry carry no commit of their
    own, so `git log` would read a live agent's uncommitted work as dead; and the index mtime
    is no signal at all, since the daemon's own `git status` rewrites it.
    """
    head = _run(["git", "log", "-1", "--format=%ct", "HEAD"], path)
    # An unborn branch has no commit to date from; the checkout's own mtime stands in for it.
    newest = float(head) if head.isdigit() else (_mtime(path) or 0.0)
    for relative in status_paths(status_text)[:_TOUCHED_PATH_LIMIT]:
        stamp = _mtime(path / relative)
        if stamp is not None and stamp > newest:
            newest = stamp
    return datetime.fromtimestamp(newest, timezone.utc).isoformat()


def _belongs_to(path: Path, repo: Path) -> bool:
    """Whether `path` is a checkout of `repo` rather than some unrelated clone.

    Every linked worktree shares its main repository's git directory, so the common dir is the
    identity that survives being nested under `worktree_root`: a stranger clone dropped there
    reports its own. Without this any git checkout under the root was adopted as a worktree,
    with sessions and a dev port keyed to it (audit D9).
    """
    common = _run(["git", "rev-parse", "--path-format=absolute", "--git-common-dir"], path)
    if not common:
        return False
    try:
        resolved = Path(common).resolve()
    except OSError:
        return False
    # A non-bare repo keeps it at <repo>/.git; a bare one is its own common dir.
    return resolved in (_resolve(repo / ".git"), _resolve(repo))


def _resolve(path: Path) -> Path | None:
    try:
        return path.resolve()
    except OSError:
        return None


def _status(path: Path, project: str, repo: Path) -> Worktree | None:
    if not _belongs_to(path, repo):
        return None
    status_text = _run(
        # Without `quotePath=false` git C-escapes every non-ASCII path, and the escaped form
        # does not stat — a worktree whose only fresh file is `café.md` would read as dead.
        ["git", "-c", "core.quotePath=false", "status", "--porcelain=v1", "--branch"],
        path,
    )
    parsed = parse_status_branch(status_text)
    if parsed is None:
        return None
    branch, dirty, ahead, behind = parsed
    return Worktree(
        project=project,
        name=path.name,
        path=path,
        branch=branch,
        dirty=dirty,
        ahead=ahead,
        behind=behind,
        touched_at=_touched_at(path, status_text),
    )


def status_of(project: Project, path: Path) -> Worktree | None:
    """One worktree's status, admitting exactly what `discover` would: a real directory
    (not a symlink) under the project's root that is a git checkout.

    `Path.parent` is lexical, so `worktree_root / ".."` still parents to `worktree_root` and
    would escape the root whenever it resolves to another checkout. The name check below is
    what actually closes that, and it lives here rather than only in the calling route.
    """
    if path.name in ("", ".", ".."):
        return None
    if path.parent != project.worktree_root or not path.is_dir() or path.is_symlink():
        return None
    return _status(path, project.name, project.repo)


def discover(project: Project) -> list[Worktree]:
    if not project.worktree_root.exists():
        return []
    entries = [
        entry
        for entry in sorted(project.worktree_root.iterdir())
        if entry.is_dir() and not entry.is_symlink()
    ]
    if not entries:
        return []
    # Each status is an independent subprocess round-trip, so a serial loop made the tree cost
    # grow linearly with the worktree count. Bounded so a large root cannot fork-bomb the box.
    with ThreadPoolExecutor(max_workers=min(8, len(entries))) as pool:
        statuses = pool.map(lambda entry: _status(entry, project.name, project.repo), entries)
    return [worktree for worktree in statuses if worktree is not None]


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
