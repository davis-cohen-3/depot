from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from depot.config import Project
from depot.worktrees import (
    add_worktree,
    discover,
    remove_worktree,
    setup_env,
    validate_branch_name,
)


def _git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


def make_repo(tmp_path: Path) -> Path:
    repo = tmp_path / "repo"
    repo.mkdir()
    _git("init", "-q", "-b", "main", str(repo))
    _git(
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
    return repo


def make_project(tmp_path: Path, **overrides: object) -> Project:
    repo = make_repo(tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    return Project(name="p", repo=repo, worktree_root=root, **overrides)  # type: ignore[arg-type]


# --- validate_branch_name -------------------------------------------------


@pytest.mark.parametrize("name", ["main", "feat/x", "release-1.2.3", "fix/bug_42"])
def test_validate_accepts_ordinary_branch_names(tmp_path: Path, name: str) -> None:
    ok, reason = validate_branch_name(tmp_path, name)

    assert ok is True
    assert reason == ""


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
        "feat/-bar",  # leading-dash in the DERIVED dir segment must also be rejected
    ],
)
def test_validate_rejects_dangerous_names(tmp_path: Path, name: str) -> None:
    ok, reason = validate_branch_name(tmp_path, name)

    assert ok is False
    assert reason


def test_validate_treats_feat_and_fix_as_valid_but_same_dir(tmp_path: Path) -> None:
    ok_feat, _ = validate_branch_name(tmp_path, "feat/x")
    ok_fix, _ = validate_branch_name(tmp_path, "fix/x")

    assert (ok_feat, ok_fix) == (True, True)
    assert "feat/x".split("/")[-1] == "fix/x".split("/")[-1] == "x"


# --- add_worktree ---------------------------------------------------------


def test_add_worktree_creates_dir_and_runs_no_setup(tmp_path: Path) -> None:
    marker = tmp_path / "setup-ran"
    project = make_project(tmp_path, setup_cmd=f"touch {marker}")

    ok, _ = add_worktree(project, "feat/thing")

    assert ok is True
    assert (project.worktree_root / "thing").is_dir()
    assert marker.exists() is False


def test_add_worktree_on_existing_target_reports_already_exists(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    add_worktree(project, "feat/thing")

    ok, reason = add_worktree(project, "fix/thing")

    assert ok is False
    assert "already exists" in reason


# --- setup_env ------------------------------------------------------------


def test_setup_env_carries_harness_travel_contract(tmp_path: Path) -> None:
    project = make_project(tmp_path)

    env = setup_env(project, "thing")

    assert env["DEPOT_ROOT_PATH"] == str(project.repo)
    assert env["DEPOT_WORKSPACE_NAME"] == "thing"


# --- remove_worktree (archive-fail-abort hotspot) -------------------------


def add_feat(project: Project) -> object:
    subprocess.run(
        [
            "git",
            "-C",
            str(project.repo),
            "worktree",
            "add",
            str(project.worktree_root / "feat"),
            "-b",
            "feat",
        ],
        check=True,
        capture_output=True,
    )
    return next(w for w in discover(project) if w.name == "feat")


def test_remove_worktree_aborts_when_archive_cmd_fails(tmp_path: Path) -> None:
    project = make_project(tmp_path, archive_cmd="exit 7")
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt)  # type: ignore[arg-type]

    assert ok is False
    assert (project.worktree_root / "feat").exists()


def test_remove_worktree_runs_archive_then_removes(tmp_path: Path) -> None:
    marker = tmp_path / "archived"
    project = make_project(tmp_path, archive_cmd=f"touch {marker}")
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt)  # type: ignore[arg-type]

    assert ok is True
    assert marker.exists()
    assert (project.worktree_root / "feat").exists() is False


def test_remove_worktree_aborts_when_archive_cmd_times_out(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = make_project(tmp_path, archive_cmd="sleep 1")
    wt = add_feat(project)
    import depot.worktrees as wt_mod

    real_run = subprocess.run

    def fake_run(args, **kwargs):  # type: ignore[no-untyped-def]
        if kwargs.get("shell"):
            raise subprocess.TimeoutExpired(cmd=args, timeout=120)
        return real_run(args, **kwargs)

    monkeypatch.setattr(wt_mod.subprocess, "run", fake_run)

    ok, _ = remove_worktree(project, wt)  # type: ignore[arg-type]

    assert ok is False
    assert (project.worktree_root / "feat").exists()


def test_remove_worktree_with_no_archive_cmd_removes_directly(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt)  # type: ignore[arg-type]

    assert ok is True
    assert (project.worktree_root / "feat").exists() is False
