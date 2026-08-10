"""Read a single worktree file for the artifact viewer.

Confinement first (``confine.resolve_within``), then an allowlist: markdown by extension, otherwise
plaintext. The raw file content is returned — rendering is the client's job — so nothing here ever
emits HTML. Binary and oversized files are refused rather than mangled.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from depot.daemon.confine import resolve_within

ArtifactKind = Literal["markdown", "plaintext"]

_MARKDOWN_SUFFIXES = {".md", ".markdown"}
_MAX_FILE_BYTES = 2_000_000
_SNIFF_BYTES = 8192


class Unrenderable(ValueError):
    """The file is binary — there is no safe text rendering."""


class TooLarge(ValueError):
    """The file exceeds the artifact size cap."""


@dataclass(frozen=True)
class Artifact:
    path: str
    kind: ArtifactKind
    content: str


def read_artifact(root: Path, requested: str) -> Artifact:
    resolved = resolve_within(root, requested)  # raises PathEscape on any escape
    if not resolved.is_file():
        raise FileNotFoundError(requested)
    if resolved.stat().st_size > _MAX_FILE_BYTES:
        raise TooLarge(requested)
    data = resolved.read_bytes()
    if b"\x00" in data[:_SNIFF_BYTES]:
        raise Unrenderable(requested)
    kind: ArtifactKind = (
        "markdown" if resolved.suffix.lower() in _MARKDOWN_SUFFIXES else "plaintext"
    )
    rel = resolved.relative_to(root.resolve())
    return Artifact(path=str(rel), kind=kind, content=data.decode("utf-8", "replace"))
