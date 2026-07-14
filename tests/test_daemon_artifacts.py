from __future__ import annotations

from pathlib import Path

import pytest

from depot.daemon import artifacts, confine


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    (root / "specs").mkdir(parents=True)
    (root / "specs" / "spec.md").write_text("# Spec\n\nbody\n")
    return root


def test_md_file_returns_markdown_with_raw_content(tmp_path: Path) -> None:
    root = _root(tmp_path)

    artifact = artifacts.read_artifact(root, "specs/spec.md")

    assert artifact.kind == "markdown"
    assert artifact.content == "# Spec\n\nbody\n"


def test_markdown_extension_returns_markdown(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "readme.markdown").write_text("hi\n")

    assert artifacts.read_artifact(root, "readme.markdown").kind == "markdown"


def test_non_markdown_text_returns_plaintext(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "notes.txt").write_text("plain\n")

    artifact = artifacts.read_artifact(root, "notes.txt")

    assert artifact.kind == "plaintext"
    assert artifact.content == "plain\n"


def test_returned_path_is_normalized_relative(tmp_path: Path) -> None:
    root = _root(tmp_path)

    artifact = artifacts.read_artifact(root, "specs/../specs/spec.md")

    assert artifact.path == "specs/spec.md"


def test_traversal_request_raises_path_escape(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (tmp_path / "secret.txt").write_text("SECRET\n")

    with pytest.raises(confine.PathEscape):
        artifacts.read_artifact(root, "../secret.txt")


def test_missing_file_raises_file_not_found(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(FileNotFoundError):
        artifacts.read_artifact(root, "specs/ghost.md")


def test_directory_raises_file_not_found(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(FileNotFoundError):
        artifacts.read_artifact(root, "specs")


def test_binary_file_raises_unrenderable(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "blob.md").write_bytes(b"# title\x00\x01binary\n")

    with pytest.raises(artifacts.Unrenderable):
        artifacts.read_artifact(root, "blob.md")


def test_oversized_file_raises_too_large(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "big.md").write_bytes(b"a" * (artifacts._MAX_FILE_BYTES + 1))

    with pytest.raises(artifacts.TooLarge):
        artifacts.read_artifact(root, "big.md")
