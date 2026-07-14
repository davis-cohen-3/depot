from __future__ import annotations

from pathlib import Path

import pytest

from depot.daemon import confine


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "wt"
    (root / "sub").mkdir(parents=True)
    (root / "tracked.txt").write_text("in-root\n")
    (root / "sub" / "note.md").write_text("# note\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "secret.txt").write_text("SECRET\n")
    return root


def test_valid_nested_file_resolves_under_root(tmp_path: Path) -> None:
    root = _root(tmp_path)

    resolved = confine.resolve_within(root, "sub/note.md")

    assert resolved == (root / "sub" / "note.md").resolve()
    assert resolved.is_relative_to(root.resolve())


def test_empty_request_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "")


def test_absolute_request_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, str(tmp_path / "outside" / "secret.txt"))


def test_absolute_system_path_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "/etc/passwd")


def test_nul_byte_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "tracked.txt\x00.md")


def test_dotdot_escape_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "../outside/secret.txt")


def test_deep_dotdot_escape_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "sub/../../outside/secret.txt")


def test_net_inside_dotdot_is_allowed(tmp_path: Path) -> None:
    root = _root(tmp_path)

    resolved = confine.resolve_within(root, "sub/../tracked.txt")

    assert resolved == (root / "tracked.txt").resolve()


def test_symlink_to_outside_file_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "passwd").symlink_to(tmp_path / "outside" / "secret.txt")

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "passwd")


def test_symlink_dir_used_to_escape_is_rejected(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "escape").symlink_to(tmp_path / "outside")

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "escape/secret.txt")


def test_symlink_pointing_inside_root_is_allowed(tmp_path: Path) -> None:
    root = _root(tmp_path)
    (root / "inlink").symlink_to(root / "tracked.txt")

    resolved = confine.resolve_within(root, "inlink")

    assert resolved == (root / "tracked.txt").resolve()


def test_symlink_loop_is_rejected(tmp_path: Path) -> None:
    # A self-referential symlink makes Path.resolve() raise RuntimeError, not OSError.
    root = _root(tmp_path)
    (root / "loop").symlink_to(root / "loop")

    with pytest.raises(confine.PathEscape):
        confine.resolve_within(root, "loop")
