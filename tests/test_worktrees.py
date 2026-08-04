from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from depot.config import Project
from depot.worktrees import add_worktree, discover, remove_worktree, validate_branch_name


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


def make_project(tmp_path: Path) -> Project:
    repo = tmp_path / "repo"
    repo.mkdir()
    git("init", "-q", "-b", "main", str(repo))
    git(
        "-C",
        str(repo),
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "--allow-empty",
        "-q",
        "-m",
        "init",
    )
    origin = tmp_path / "origin.git"
    git("init", "-q", "--bare", str(origin))
    git("-C", str(repo), "remote", "add", "origin", str(origin))
    git("-C", str(repo), "push", "-q", "-u", "origin", "main")
    git("-C", str(origin), "symbolic-ref", "HEAD", "refs/heads/main")
    root = tmp_path / "worktrees"
    root.mkdir()
    return Project("depot", repo, root)


@pytest.mark.parametrize("name", ["main", "feat/x", "release-1.2.3", "fix/bug_42"])
def test_validate_accepts_ordinary_branch_names(tmp_path: Path, name: str) -> None:
    assert validate_branch_name(tmp_path, name) == (True, "")


@pytest.mark.parametrize(
    "name",
    [
        "",
        "--flag",
        "-x",
        "foo/..",
        "x/.",
        "..",
        ".",
        "foo\nbar",
        "feat/café",
        "foo..bar",
        "a b",
        "foo/--flag",
        "feat/-bar",
    ],
)
def test_validate_rejects_dangerous_branch_names(tmp_path: Path, name: str) -> None:
    ok, reason = validate_branch_name(tmp_path, name)
    assert ok is False
    assert reason


def test_add_worktree_is_git_only_and_does_not_create_workspace_files(tmp_path: Path) -> None:
    project = make_project(tmp_path)

    ok, message = add_worktree(project, "feat/thing")

    assert ok is True
    assert message
    target = project.worktree_root / "thing"
    assert target.is_dir()
    assert not (target / ".workspace").exists()


def test_add_worktree_rejects_colliding_derived_directory(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    assert add_worktree(project, "feat/thing")[0] is True

    ok, reason = add_worktree(project, "fix/thing")

    assert ok is False
    assert "already exists" in reason


def test_add_worktree_uses_fresh_origin_base(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    updater = tmp_path / "updater"
    git("clone", "-q", str(tmp_path / "origin.git"), str(updater))
    git("-C", str(updater), "config", "user.email", "t@t")
    git("-C", str(updater), "config", "user.name", "t")
    git("-C", str(updater), "commit", "--allow-empty", "-q", "-m", "remote update")
    git("-C", str(updater), "push", "-q", "origin", "main")
    remote_head = subprocess.run(
        ["git", "-C", str(updater), "rev-parse", "HEAD"], check=True, capture_output=True, text=True
    ).stdout.strip()

    assert add_worktree(project, "feat/fresh")[0] is True
    created_head = subprocess.run(
        ["git", "-C", str(project.worktree_root / "fresh"), "rev-parse", "HEAD"],
        check=True,
        capture_output=True,
        text=True,
    ).stdout.strip()
    assert created_head == remote_head


def test_remove_worktree_is_direct_and_has_no_archive_hook(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    assert add_worktree(project, "feat/remove")[0] is True
    worktree = next(item for item in discover(project) if item.name == "remove")

    ok, _ = remove_worktree(project, worktree)

    assert ok is True
    assert not worktree.path.exists()
