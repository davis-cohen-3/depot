from __future__ import annotations

import os
import subprocess
from datetime import datetime, timezone
from pathlib import Path

import pytest

from depot.config import Project
from depot.ports import seed_port
from depot.worktrees import (
    add_worktree,
    create_worktree,
    discover,
    parse_status_branch,
    remove_worktree,
    setup_env,
    status_of,
    status_paths,
    validate_branch_name,
)


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


def make_project(tmp_path: Path, **fields: str) -> Project:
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
    return Project("depot", repo, root, **fields)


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


def test_add_worktree_never_runs_setup(tmp_path: Path) -> None:
    marker = tmp_path / "setup-ran"
    project = make_project(tmp_path, setup_cmd=f"touch {marker}")

    ok, _ = add_worktree(project, "feat/thing")

    assert ok is True
    assert marker.exists() is False


def test_create_worktree_runs_setup_buffered(tmp_path: Path) -> None:
    project = make_project(tmp_path, setup_cmd="echo setup-output && touch setup-ran")

    ok, output = create_worktree(project, "feat/thing")

    assert ok is True
    assert "setup-output" in output
    assert (project.worktree_root / "thing" / "setup-ran").exists()


def test_create_worktree_reports_setup_failure(tmp_path: Path) -> None:
    project = make_project(tmp_path, setup_cmd="echo boom >&2; exit 3")

    ok, output = create_worktree(project, "feat/thing")

    assert ok is False
    assert "boom" in output


def test_setup_env_carries_harness_travel_contract(tmp_path: Path) -> None:
    project = make_project(tmp_path)

    env = setup_env(project, "thing")

    assert env["DEPOT_ROOT_PATH"] == str(project.repo)
    assert env["DEPOT_WORKSPACE_NAME"] == "thing"


def add_feat(project: Project):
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
    return next(item for item in discover(project) if item.name == "feat")


def test_remove_worktree_aborts_when_archive_cmd_fails(tmp_path: Path) -> None:
    project = make_project(tmp_path, archive_cmd="exit 7")
    wt = add_feat(project)

    ok, message = remove_worktree(project, wt)

    assert ok is False
    assert "archive_cmd failed" in message
    assert (project.worktree_root / "feat").exists()


def test_remove_worktree_runs_archive_then_removes(tmp_path: Path) -> None:
    marker = tmp_path / "archived"
    project = make_project(tmp_path, archive_cmd=f"touch {marker}")
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt)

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

    def fake_run(args, **kwargs):
        if kwargs.get("shell"):
            raise subprocess.TimeoutExpired(cmd=args, timeout=120)
        return real_run(args, **kwargs)

    monkeypatch.setattr(wt_mod.subprocess, "run", fake_run)

    ok, message = remove_worktree(project, wt)

    assert ok is False
    assert "timed out" in message
    assert (project.worktree_root / "feat").exists()


def test_remove_worktree_with_no_archive_cmd_removes_directly(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt)

    assert ok is True
    assert (project.worktree_root / "feat").exists() is False


def test_archive_hook_rederives_the_seeded_depot_port(tmp_path: Path) -> None:
    captured = tmp_path / "captured-port"
    project = make_project(tmp_path, archive_cmd=f'echo "$DEPOT_PORT" > {captured}')
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt)

    assert ok is True
    assert captured.read_text().strip() == str(seed_port("depot", "feat"))


def test_archive_hook_prefers_recorded_dev_port_over_seed(tmp_path: Path) -> None:
    captured = tmp_path / "captured-port"
    project = make_project(tmp_path, archive_cmd=f'echo "$DEPOT_PORT" > {captured}')
    wt = add_feat(project)

    ok, _ = remove_worktree(project, wt, dev_port=43999)

    assert ok is True
    assert captured.read_text().strip() == "43999"
    assert 43999 != seed_port("depot", "feat")


@pytest.mark.parametrize(
    "text, expected",
    [
        ("## main\n", ("main", False, 0, 0)),
        ("## main...origin/main\n", ("main", False, 0, 0)),
        ("## main...origin/main [ahead 2, behind 1]\n", ("main", False, 2, 1)),
        ("## main...origin/main [ahead 3]\n", ("main", False, 3, 0)),
        ("## main...origin/main [behind 4]\n", ("main", False, 0, 4)),
        ("## feat/x...origin/feat/x [ahead 1]\n", ("feat/x", False, 1, 0)),
        ("## HEAD (no branch)\n", ("HEAD", False, 0, 0)),
        ("## No commits yet on main\n", ("main", False, 0, 0)),
        ("## No commits yet on main\n?? a.txt\n", ("main", True, 0, 0)),
        # git prints this when an unborn branch has upstream config set by hand.
        ("## No commits yet on main...origin/main [gone]\n", ("main", False, 0, 0)),
        ("## main...origin/main [gone]\n", ("main", False, 0, 0)),
        ("## main\n?? untracked\n", ("main", True, 0, 0)),
        ("## main\n M tracked.py\n", ("main", True, 0, 0)),
        ("## main...origin/main [ahead 2, behind 1]\n?? u\n M t\n", ("main", True, 2, 1)),
    ],
)
def test_parse_status_branch_covers_every_porcelain_header_form(
    text: str, expected: tuple[str, bool, int, int]
) -> None:
    assert parse_status_branch(text) == expected


def test_parse_status_branch_rejects_output_without_a_header() -> None:
    assert parse_status_branch("") is None
    assert parse_status_branch("fatal: not a git repository\n") is None


@pytest.mark.parametrize(
    "text, expected",
    [
        ("## main\n", []),
        ("## main\n?? untracked.txt\n", ["untracked.txt"]),
        ("## main\n M tracked.py\n", ["tracked.py"]),
        ("## main\nA  added.py\n", ["added.py"]),
        # A rename is dated by the name that now exists on disk, not the one that does not.
        ("## main\nR  old.py -> new.py\n", ["new.py"]),
        ("## main\nC  src.py -> copy.py\n", ["copy.py"]),
        # Deleted paths come back and are dropped later by failing to stat.
        ("## main\n D gone.py\n", ["gone.py"]),
        # An untracked directory is listed with its trailing slash and stats as-is.
        ("## main\n?? build/\n", ["build/"]),
        ("## main\n?? a b.txt\n", ["a b.txt"]),
        ("## main...origin/main [ahead 2]\n M t.py\n?? u.txt\n", ["t.py", "u.txt"]),
        # Truncated or blank lines carry no path.
        ("## main\n\n M \n", []),
    ],
)
def test_status_paths_reads_every_porcelain_line_form(text: str, expected: list[str]) -> None:
    assert status_paths(text) == expected


def test_touched_at_dates_a_backdated_commit_then_follows_uncommitted_work(
    tmp_path: Path,
) -> None:
    project = make_project(tmp_path)
    add_feat(project)
    checkout = project.worktree_root / "feat"

    # A worktree whose only commit is old reads as old — this is what the 30-day staleness cut
    # is measured against.
    backdated = "2026-01-02T03:04:05+00:00"
    (checkout / "tracked.py").write_text("x = 1\n")
    git("-C", str(checkout), "add", "tracked.py")
    subprocess.run(
        [
            "git",
            "-C",
            str(checkout),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "-m",
            "old",
        ],
        check=True,
        capture_output=True,
        env={**os.environ, "GIT_AUTHOR_DATE": backdated, "GIT_COMMITTER_DATE": backdated},
    )
    old = status_of(project, checkout)
    assert old is not None
    assert old.touched_at == backdated

    # An untracked file written now moves it to now even though HEAD has not budged: a worktree
    # worked in without a commit must never read as dead.
    (checkout / "scratch.md").write_text("note\n")
    touched = status_of(project, checkout)
    assert touched is not None
    assert touched.touched_at > old.touched_at

    # A modified tracked file counts the same as an untracked one.
    (checkout / "scratch.md").unlink()
    (checkout / "tracked.py").write_text("x = 2\n")
    modified = status_of(project, checkout)
    assert modified is not None
    assert modified.touched_at > old.touched_at


def test_touched_at_reads_a_non_ascii_filename(tmp_path: Path) -> None:
    """git C-escapes non-ASCII paths unless quotePath is off, and the escaped form does not
    stat — a worktree whose only fresh file is `café.md` would read as dead."""
    project = make_project(tmp_path)
    add_feat(project)
    checkout = project.worktree_root / "feat"
    backdated = "2026-01-02T03:04:05+00:00"
    subprocess.run(
        [
            "git",
            "-C",
            str(checkout),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "-q",
            "-m",
            "old",
            "--allow-empty",
        ],
        check=True,
        capture_output=True,
        env={**os.environ, "GIT_AUTHOR_DATE": backdated, "GIT_COMMITTER_DATE": backdated},
    )
    assert (old := status_of(project, checkout)) is not None
    assert old.touched_at == backdated

    (checkout / "café-résumé.md").write_text("fresh\n")

    touched = status_of(project, checkout)
    assert touched is not None
    assert touched.touched_at > backdated


def test_touched_at_falls_back_to_the_directory_mtime_on_an_unborn_branch(
    tmp_path: Path,
) -> None:
    project = make_project(tmp_path)
    checkout = project.worktree_root / "unborn"
    # A real worktree of the project, not a bare `git init`: an unrelated checkout under the
    # root is refused outright now, so producing the unborn-branch state needs --orphan.
    git("-C", str(project.repo), "worktree", "add", "--orphan", "-q", str(checkout))

    worktree = status_of(project, checkout)

    assert worktree is not None
    expected = datetime.fromtimestamp(checkout.stat().st_mtime, timezone.utc).isoformat()
    assert worktree.touched_at == expected


def test_status_of_admits_exactly_what_discover_does(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    add_feat(project)
    (project.worktree_root / "plain").mkdir()
    (project.worktree_root / "link").symlink_to(project.worktree_root / "feat")

    assert status_of(project, project.worktree_root / "feat") == discover(project)[0]
    assert status_of(project, project.worktree_root / "plain") is None
    assert status_of(project, project.worktree_root / "link") is None
    assert status_of(project, project.worktree_root / "absent") is None
    assert status_of(project, project.repo) is None
    assert status_of(project, project.worktree_root / "feat" / ".git") is None


def test_status_of_rejects_relative_traversal_without_help_from_its_caller(
    tmp_path: Path,
) -> None:
    # `Path.parent` is lexical, so `worktree_root / ".."` still parents to worktree_root; when
    # worktree_root sits inside a checkout that resolves to a real repo. The guard belongs here,
    # not only in the route that happens to pre-filter the name today.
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
        "-q",
        "-m",
        "i",
        "--allow-empty",
    )
    nested_root = repo / "worktrees"
    nested_root.mkdir()
    project = Project("depot", repo, nested_root)

    assert status_of(project, nested_root / "..") is None
    assert status_of(project, nested_root / ".") is None
    assert status_of(project, nested_root / "") is None


def test_discover_sorts_and_skips_everything_that_is_not_a_git_checkout(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    for name in ("zebra", "alpha", "middle"):
        git(
            "-C",
            str(project.repo),
            "worktree",
            "add",
            str(project.worktree_root / name),
            "-b",
            name,
        )
    (project.worktree_root / "plain").mkdir()
    (project.worktree_root / "link").symlink_to(project.worktree_root / "alpha")
    (project.worktree_root / "loose-file").write_text("not a directory")

    found = discover(project)

    # Order must survive the thread pool, and only real checkouts may appear.
    assert [item.name for item in found] == ["alpha", "middle", "zebra"]
    assert all(item.project == "depot" for item in found)


def _foreign_checkout(tmp_path: Path, at: Path) -> Path:
    other = tmp_path / "other-repo"
    other.mkdir()
    git("init", "-q", "-b", "main", str(other))
    git(
        "-C",
        str(other),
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
    git("clone", "-q", str(other), str(at))
    return at


def test_discover_ignores_a_checkout_of_another_repo(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    create_worktree(project, "feature")
    _foreign_checkout(tmp_path, project.worktree_root / "stranger")

    found = {worktree.name for worktree in discover(project)}

    assert found == {"feature"}


def test_status_of_refuses_a_checkout_of_another_repo(tmp_path: Path) -> None:
    project = make_project(tmp_path)
    intruder = _foreign_checkout(tmp_path, project.worktree_root / "stranger")

    assert status_of(project, intruder) is None
