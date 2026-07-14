from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from depot.daemon import diff


def _git(repo: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-C", str(repo), "-c", "user.email=t@t", "-c", "user.name=t", *args],
        check=True,
        capture_output=True,
    )


def _init_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "wt"
    repo.mkdir()
    _git(repo, "init", "-q", "-b", "main")
    (repo / "tracked.txt").write_text("line one\nline two\nline three\n")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_empty_patch_yields_no_files() -> None:
    result = diff.parse_diff("")

    assert result == []


MODIFIED = """\
diff --git a/foo.txt b/foo.txt
index 1111111..2222222 100644
--- a/foo.txt
+++ b/foo.txt
@@ -1,3 +1,3 @@
 line one
-line two
+line 2
 line three
"""


def test_single_modified_file_is_one_filediff() -> None:
    (file,) = diff.parse_diff(MODIFIED)

    assert file.path == "foo.txt"
    assert file.old_path is None
    assert file.status == "modified"


def test_modified_hunk_lines_carry_kinds_and_line_numbers() -> None:
    (file,) = diff.parse_diff(MODIFIED)

    (hunk,) = file.hunks

    assert hunk.header == "@@ -1,3 +1,3 @@"
    assert [(line.kind, line.content, line.old_n, line.new_n) for line in hunk.lines] == [
        ("context", "line one", 1, 1),
        ("del", "line two", 2, None),
        ("add", "line 2", None, 2),
        ("context", "line three", 3, 3),
    ]


def test_additions_and_deletions_are_counted() -> None:
    (file,) = diff.parse_diff(MODIFIED)

    assert (file.additions, file.deletions) == (1, 1)


ADDED = """\
diff --git a/new.txt b/new.txt
new file mode 100644
index 0000000..aaaaaaa
--- /dev/null
+++ b/new.txt
@@ -0,0 +1,2 @@
+alpha
+beta
"""

DELETED = """\
diff --git a/gone.txt b/gone.txt
deleted file mode 100644
index aaaaaaa..0000000
--- a/gone.txt
+++ /dev/null
@@ -1,2 +0,0 @@
-alpha
-beta
"""

RENAMED = """\
diff --git a/old/name.txt b/new/name.txt
similarity index 82%
rename from old/name.txt
rename to new/name.txt
index 1111111..2222222 100644
--- a/old/name.txt
+++ b/new/name.txt
@@ -1,2 +1,2 @@
 keep
-was
+now
"""

BINARY = """\
diff --git a/logo.png b/logo.png
index 1111111..2222222 100644
Binary files a/logo.png and b/logo.png differ
"""


def test_new_file_has_status_added() -> None:
    (file,) = diff.parse_diff(ADDED)

    assert file.path == "new.txt"
    assert file.status == "added"
    assert file.old_path is None


def test_deleted_file_has_status_deleted() -> None:
    (file,) = diff.parse_diff(DELETED)

    assert file.path == "gone.txt"
    assert file.status == "deleted"


def test_rename_records_old_path_and_status_renamed() -> None:
    (file,) = diff.parse_diff(RENAMED)

    assert file.status == "renamed"
    assert file.old_path == "old/name.txt"
    assert file.path == "new/name.txt"


def test_binary_file_is_flagged_with_no_hunks() -> None:
    (file,) = diff.parse_diff(BINARY)

    assert file.path == "logo.png"
    assert file.binary is True
    assert file.hunks == ()


SINGLE_LINE_HUNK = """\
diff --git a/one.txt b/one.txt
index 1111111..2222222 100644
--- a/one.txt
+++ b/one.txt
@@ -1 +1 @@
-old
+new
"""


def test_single_line_hunk_header_counts_as_one() -> None:
    (file,) = diff.parse_diff(SINGLE_LINE_HUNK)

    (hunk,) = file.hunks
    assert hunk.header == "@@ -1 +1 @@"
    assert [(line.kind, line.old_n, line.new_n) for line in hunk.lines] == [
        ("del", 1, None),
        ("add", None, 1),
    ]


def test_two_files_in_one_patch() -> None:
    files = diff.parse_diff(MODIFIED + ADDED)

    assert [file.path for file in files] == ["foo.txt", "new.txt"]


def test_clean_worktree_has_no_files(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)

    result = diff.worktree_diff(repo)

    assert result.files == ()


def test_tracked_edit_shows_file_with_hunks(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "tracked.txt").write_text("line one\nline TWO\nline three\n")

    (file,) = diff.worktree_diff(repo).files

    assert file.path == "tracked.txt"
    assert file.status == "modified"
    assert (file.additions, file.deletions) == (1, 1)
    assert file.hunks


def test_staged_edit_still_shows(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "tracked.txt").write_text("line one\nline TWO\nline three\n")
    _git(repo, "add", "tracked.txt")

    (file,) = diff.worktree_diff(repo).files

    assert file.path == "tracked.txt"
    assert file.hunks


def test_untracked_file_shows_as_untracked_all_add(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "new.md").write_text("# hello\nworld\n")

    files = {file.path: file for file in diff.worktree_diff(repo).files}

    new = files["new.md"]
    assert new.status == "untracked"
    assert new.binary is False
    assert new.additions == 2
    (hunk,) = new.hunks
    assert [(line.kind, line.content) for line in hunk.lines] == [
        ("add", "# hello"),
        ("add", "world"),
    ]


def test_binary_untracked_file_is_flagged_with_no_hunks(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    (repo / "blob.bin").write_bytes(b"\x89PNG\x00\x01\x02\x03\xff")

    (file,) = diff.worktree_diff(repo).files

    assert file.path == "blob.bin"
    assert file.status == "untracked"
    assert file.binary is True
    assert file.hunks == ()


def test_large_untracked_file_is_listed_without_hunks(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(diff, "_MAX_UNTRACKED_BYTES", 8)
    repo = _init_repo(tmp_path)
    (repo / "big.txt").write_text("way more than eight bytes\n")

    (file,) = diff.worktree_diff(repo).files

    assert file.path == "big.txt"
    assert file.status == "untracked"
    assert file.binary is False
    assert file.hunks == ()


def test_staged_rename_is_detected(tmp_path: Path) -> None:
    repo = _init_repo(tmp_path)
    _git(repo, "mv", "tracked.txt", "renamed.txt")

    (file,) = diff.worktree_diff(repo).files

    assert file.status == "renamed"
    assert file.old_path == "tracked.txt"
    assert file.path == "renamed.txt"
