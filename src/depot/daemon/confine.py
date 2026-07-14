"""Worktree-root confinement for the read-only file endpoint.

The one job here is to turn an untrusted relative request into a real path that is provably inside
a worktree root — rejecting absolute paths, ``..`` escapes, and symlinks that point outside. Kept
framework-free (raises ``PathEscape``, no HTTP) so the traversal tests target it directly.
"""

from __future__ import annotations

from pathlib import Path


class PathEscape(ValueError):
    """The requested path would resolve outside the worktree root."""


def resolve_within(root: Path, requested: str) -> Path:
    if not requested or "\x00" in requested:
        raise PathEscape("empty or invalid path")
    if Path(requested).is_absolute():
        raise PathEscape(f"absolute path not allowed: {requested!r}")
    root_real = root.resolve()
    # resolve() collapses ``..`` AND follows every symlink to its real target, so a link that
    # points outside lands outside root_real and fails the containment check below.
    try:
        resolved = (root_real / requested).resolve()
    except (OSError, RuntimeError) as exc:
        # RuntimeError is pathlib's own symlink-loop signal (ELOOP); OSError covers other
        # resolution failures. Either way the path is unusable → reject, never a bare 500.
        raise PathEscape(f"cannot resolve path: {requested!r}") from exc
    if not resolved.is_relative_to(root_real):
        raise PathEscape(f"path escapes worktree root: {requested!r}")
    return resolved
