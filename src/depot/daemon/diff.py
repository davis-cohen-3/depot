"""Working-tree git diff → JSON file-list + hunks. The parser is pure text-in/data-out."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")

# Above this an untracked file is listed without a synthesized hunk — a git-diff-sized blob has
# no place in a working-tree overview, and the parsed patch is what rides the response.
_MAX_UNTRACKED_BYTES = 1_000_000


LineKind = Literal["context", "add", "del"]
FileStatus = Literal["modified", "added", "deleted", "renamed", "untracked"]


@dataclass(frozen=True)
class DiffLine:
    kind: LineKind
    content: str
    old_n: int | None
    new_n: int | None


@dataclass(frozen=True)
class Hunk:
    header: str
    lines: tuple[DiffLine, ...]


@dataclass(frozen=True)
class FileDiff:
    path: str
    old_path: str | None
    status: FileStatus
    binary: bool
    additions: int
    deletions: int
    hunks: tuple[Hunk, ...]


@dataclass(frozen=True)
class WorktreeDiff:
    files: tuple[FileDiff, ...]


def _strip_prefix(path: str) -> str:
    if path.startswith(("a/", "b/")):
        return path[2:]
    return path


def _git_line_paths(line: str) -> tuple[str, str]:
    """Fallback path source for sections without ---/+++ (binary, pure rename)."""
    rest = line[len("diff --git ") :]
    if rest.startswith("a/") and " b/" in rest:
        old, new = rest.split(" b/", 1)
        return _strip_prefix(old), new
    parts = rest.split()
    if len(parts) == 2:
        return _strip_prefix(parts[0]), _strip_prefix(parts[1])
    return "", ""


def _parse_hunk(header: str, body: list[str]) -> Hunk:
    match = _HUNK_RE.match(header)
    assert match is not None
    old_n = int(match.group(1))
    new_n = int(match.group(3))
    lines: list[DiffLine] = []
    for raw in body:
        marker, content = raw[:1], raw[1:]
        if marker == "+":
            lines.append(DiffLine("add", content, None, new_n))
            new_n += 1
        elif marker == "-":
            lines.append(DiffLine("del", content, old_n, None))
            old_n += 1
        else:
            lines.append(DiffLine("context", content, old_n, new_n))
            old_n += 1
            new_n += 1
    return Hunk(header=header, lines=tuple(lines))


def _parse_file(lines: list[str]) -> FileDiff:
    fallback_old, fallback_new = _git_line_paths(lines[0])
    minus_path: str | None = None
    plus_path: str | None = None
    rename_from: str | None = None
    rename_to: str | None = None
    status: FileStatus = "modified"
    binary = False
    hunks: list[Hunk] = []
    header: str | None = None
    body: list[str] = []
    for line in lines[1:]:
        if line.startswith("@@ "):
            if header is not None:
                hunks.append(_parse_hunk(header, body))
            header, body = line, []
        elif header is not None:
            body.append(line)
        elif line.startswith("new file mode"):
            status = "added"
        elif line.startswith("deleted file mode"):
            status = "deleted"
        elif line.startswith("rename from "):
            rename_from, status = line[len("rename from ") :], "renamed"
        elif line.startswith("rename to "):
            rename_to = line[len("rename to ") :]
        elif line.startswith("Binary files") or line.startswith("GIT binary patch"):
            binary = True
        elif line.startswith("--- "):
            target = line[4:]
            minus_path = None if target == "/dev/null" else _strip_prefix(target)
        elif line.startswith("+++ "):
            target = line[4:]
            plus_path = None if target == "/dev/null" else _strip_prefix(target)
    if header is not None:
        hunks.append(_parse_hunk(header, body))
    old_side = rename_from or minus_path or fallback_old
    new_side = rename_to or plus_path or fallback_new
    path = new_side or old_side or ""
    old_path = old_side if status == "renamed" else None
    additions = sum(line.kind == "add" for hunk in hunks for line in hunk.lines)
    deletions = sum(line.kind == "del" for hunk in hunks for line in hunk.lines)
    return FileDiff(
        path=path,
        old_path=old_path,
        status=status,
        binary=binary,
        additions=additions,
        deletions=deletions,
        hunks=tuple(hunks),
    )


def parse_diff(patch: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: list[str] = []
    for line in patch.splitlines():
        if line.startswith("diff --git "):
            if current:
                files.append(_parse_file(current))
            current = [line]
        elif current:
            current.append(line)
    if current:
        files.append(_parse_file(current))
    return files


def _run(args: list[str], cwd: Path) -> str:
    result = subprocess.run(args, cwd=cwd, capture_output=True, text=True, timeout=10)
    return result.stdout if result.returncode == 0 else ""


def _untracked_filediff(root: Path, rel: str) -> FileDiff:
    full = root / rel
    binary = False
    hunks: tuple[Hunk, ...] = ()
    additions = 0
    try:
        # Don't read through a symlink or special file — a symlink could point outside the tree.
        if full.is_file() and not full.is_symlink():
            if full.stat().st_size > _MAX_UNTRACKED_BYTES:
                # Too big to synthesize a hunk — sniff only, so a giant blob never loads whole.
                with full.open("rb") as handle:
                    binary = b"\x00" in handle.read(8192)
            else:
                data = full.read_bytes()
                if b"\x00" in data[:8192]:
                    binary = True
                else:
                    rows = data.decode("utf-8", "replace").split("\n")
                    if rows and rows[-1] == "":
                        rows.pop()  # drop the phantom row after a trailing newline
                    lines = tuple(DiffLine("add", row, None, i + 1) for i, row in enumerate(rows))
                    if lines:
                        hunks = (Hunk(f"@@ -0,0 +1,{len(lines)} @@", lines),)
                        additions = len(lines)
    except OSError:
        pass
    return FileDiff(
        path=rel,
        old_path=None,
        status="untracked",
        binary=binary,
        additions=additions,
        deletions=0,
        hunks=hunks,
    )


def worktree_diff(path: Path) -> WorktreeDiff:
    """Working-tree-vs-HEAD diff (staged + unstaged) plus untracked files, parsed to JSON.

    Assumes HEAD exists (every real worktree branches off a commit via `add_worktree`); on a
    commit-less repo `git diff HEAD` fails and `_run` returns "", so only untracked files show.
    """
    patch = _run(
        ["git", "-c", "core.quotepath=false", "diff", "--no-color", "--no-ext-diff", "-M", "HEAD"],
        path,
    )
    files = parse_diff(patch)
    others = _run(["git", "ls-files", "--others", "--exclude-standard", "-z"], path)
    files.extend(_untracked_filediff(path, rel) for rel in others.split("\0") if rel)
    files.sort(key=lambda file: file.path)
    return WorktreeDiff(files=tuple(files))
