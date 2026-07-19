from __future__ import annotations

import fcntl
import io
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest
import yaml

import depot.project_registry as project_registry
from depot.cli import run
from depot.project_registry import ProjectRegistryError, ProjectRegistryService


def make_repo(path: Path) -> Path:
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.email=test@example.com",
            "-c",
            "user.name=Test",
            "commit",
            "--allow-empty",
            "-q",
            "-m",
            "initial",
        ],
        check=True,
    )
    return path


def test_adds_existing_local_repository_and_preserves_profiles(tmp_path: Path) -> None:
    config_path = tmp_path / "config" / "projects.yaml"
    config_path.parent.mkdir()
    config_path.write_text(
        "profiles:\n  claude:\n    launch: claude {prompt}\nprojects: {}\n",
        encoding="utf-8",
    )
    repo = make_repo(tmp_path / "code" / "depot")
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)

    project = service.add_local(name="depot", repo=repo)

    assert project.name == "depot"
    assert project.repo == repo.resolve()
    assert project.worktree_root == (tmp_path / "workspaces" / "depot").resolve()
    assert project.worktree_root.is_dir()
    persisted = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert persisted["profiles"] == {"claude": {"launch": "claude {prompt}"}}
    assert persisted["projects"]["depot"] == {
        "repo": str(repo.resolve()),
        "worktree_root": str(project.worktree_root),
        "single_instance": True,
    }


def test_duplicate_project_name_is_rejected_without_mutating_registry(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    first_repo = make_repo(tmp_path / "first")
    second_repo = make_repo(tmp_path / "second")
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)
    service.add_local(name="depot", repo=first_repo)
    before = config_path.read_bytes()

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_local(name="depot", repo=second_repo)

    assert caught.value.code == "project_exists"
    assert config_path.read_bytes() == before


def test_non_git_local_repository_is_rejected_without_side_effects(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    source = tmp_path / "code" / "notes"
    source.mkdir(parents=True)
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)
    before = config_path.read_bytes()

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_local(name="notes", repo=source)

    assert caught.value.code == "repository_invalid"
    assert config_path.read_bytes() == before
    assert not (tmp_path / "workspaces" / "notes").exists()


def test_add_local_persists_explicit_project_configuration(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    repo = make_repo(tmp_path / "code" / "depot")
    worktree_root = tmp_path / "custom-worktrees"
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)

    project = service.add_local(
        name="depot",
        repo=repo,
        worktree_root=worktree_root,
        setup_cmd="make setup",
        dev_cmd="make dev",
        archive_cmd="./scripts/archive.sh",
        single_instance=False,
    )

    assert project.worktree_root == worktree_root.resolve()
    assert project.setup_cmd == "make setup"
    assert project.dev_cmd == "make dev"
    assert project.archive_cmd == "./scripts/archive.sh"
    assert project.single_instance is False
    persisted = yaml.safe_load(config_path.read_text(encoding="utf-8"))
    assert persisted["projects"]["depot"] == {
        "repo": str(repo.resolve()),
        "worktree_root": str(worktree_root.resolve()),
        "setup_cmd": "make setup",
        "dev_cmd": "make dev",
        "archive_cmd": "./scripts/archive.sh",
        "single_instance": False,
    }


def test_clones_github_repository_then_registers_it(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    destination = tmp_path / "code" / "depot"
    commands: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        make_repo(destination)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    service = ProjectRegistryService(config_path=config_path, home=tmp_path, runner=runner)
    worktree_root = tmp_path / "managed-worktrees"

    project = service.add_github(
        repository="davis-cohen-3/depot",
        name="depot",
        destination=destination,
        worktree_root=worktree_root,
        setup_cmd="make setup",
        dev_cmd="make dev",
        archive_cmd="make archive",
        single_instance=False,
    )

    assert commands == [["gh", "repo", "clone", "davis-cohen-3/depot", str(destination)]]
    assert project.repo == destination.resolve()
    assert project.worktree_root == worktree_root.resolve()
    assert project.setup_cmd == "make setup"
    assert project.dev_cmd == "make dev"
    assert project.archive_cmd == "make archive"
    assert project.single_instance is False


def test_github_clone_rejects_occupied_destination_before_running_command(
    tmp_path: Path,
) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    destination = tmp_path / "code" / "depot"
    destination.mkdir(parents=True)
    commands: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    service = ProjectRegistryService(config_path=config_path, home=tmp_path, runner=runner)

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_github(
            repository="davis-cohen-3/depot",
            name="depot",
            destination=destination,
        )

    assert caught.value.code == "destination_exists"
    assert commands == []


def test_github_clone_rejects_known_project_before_running_command(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "projects": {
                    "depot": {
                        "repo": "/existing/depot",
                        "worktree_root": "/existing/worktrees/depot",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    destination = tmp_path / "code" / "depot"
    commands: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    service = ProjectRegistryService(config_path=config_path, home=tmp_path, runner=runner)

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_github(
            repository="davis-cohen-3/depot",
            name="depot",
            destination=destination,
        )

    assert caught.value.code == "project_exists"
    assert commands == []
    assert not destination.exists()


def test_github_clone_failure_is_reported_without_registry_mutation(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    destination = tmp_path / "code" / "depot"

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="authentication failed")

    service = ProjectRegistryService(config_path=config_path, home=tmp_path, runner=runner)
    before = config_path.read_bytes()

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_github(
            repository="davis-cohen-3/private",
            name="private",
            destination=destination,
        )

    assert caught.value.code == "clone_failed"
    assert "authentication failed" in str(caught.value)
    assert config_path.read_bytes() == before


def test_missing_github_cli_has_stable_error(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")

    def runner(_: list[str], **__: object) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("gh")

    service = ProjectRegistryService(config_path=config_path, home=tmp_path, runner=runner)

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_github(
            repository="davis-cohen-3/depot",
            name="depot",
            destination=tmp_path / "code" / "depot",
        )

    assert caught.value.code == "github_cli_unavailable"


@pytest.mark.parametrize("name", ["", "../escape", "has/slash", "two words", "-flag"])
def test_invalid_project_name_is_rejected(tmp_path: Path, name: str) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    repo = make_repo(tmp_path / "code" / "depot")
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)
    before = config_path.read_bytes()

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_local(name=name, repo=repo)

    assert caught.value.code == "invalid_project_name"
    assert config_path.read_bytes() == before


def test_worktree_root_must_not_overlap_repository(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("projects: {}\n", encoding="utf-8")
    repo = make_repo(tmp_path / "code" / "depot")
    worktree_root = repo / "worktrees"
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)
    before = config_path.read_bytes()

    with pytest.raises(ProjectRegistryError) as caught:
        service.add_local(name="depot", repo=repo, worktree_root=worktree_root)

    assert caught.value.code == "worktree_root_invalid"
    assert config_path.read_bytes() == before
    assert not worktree_root.exists()


def test_project_registration_waits_for_cross_process_registry_lock(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text(
        yaml.safe_dump(
            {
                "projects": {
                    "first": {
                        "repo": "/tmp/first",
                        "worktree_root": "/tmp/worktrees/first",
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    repo = make_repo(tmp_path / "code" / "second")
    lock_path = config_path.with_name(f"{config_path.name}.lock")
    lock_path.touch()
    child_code = (
        "from pathlib import Path; "
        "from depot.project_registry import ProjectRegistryService; "
        "ProjectRegistryService(config_path=Path(__import__('sys').argv[1]), "
        "home=Path(__import__('sys').argv[3])).add_local("
        "name='second', repo=Path(__import__('sys').argv[2]))"
    )

    with lock_path.open("a+") as held:
        fcntl.flock(held.fileno(), fcntl.LOCK_EX)
        child = subprocess.Popen(
            [sys.executable, "-c", child_code, str(config_path), str(repo), str(tmp_path)],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            time.sleep(0.25)
            assert child.poll() is None
        finally:
            fcntl.flock(held.fileno(), fcntl.LOCK_UN)
    stdout, stderr = child.communicate(timeout=5)

    assert child.returncode == 0, (stdout, stderr)
    assert set(yaml.safe_load(config_path.read_text(encoding="utf-8"))["projects"]) == {
        "first",
        "second",
    }


def test_registry_replace_failure_preserves_original_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("profiles: {}\nprojects: {}\n", encoding="utf-8")
    repo = make_repo(tmp_path / "code" / "depot")
    service = ProjectRegistryService(config_path=config_path, home=tmp_path)
    before = config_path.read_bytes()

    def fail_replace(_: Path, __: Path) -> None:
        raise OSError("simulated replace failure")

    monkeypatch.setattr(project_registry, "_replace", fail_replace, raising=False)

    with pytest.raises(OSError, match="simulated replace failure"):
        service.add_local(name="depot", repo=repo)

    assert config_path.read_bytes() == before
    assert list(tmp_path.glob(".projects.yaml.tmp-*")) == []


def test_project_add_cli_registers_local_repository(tmp_path: Path) -> None:
    config_path = tmp_path / "projects.yaml"
    config_path.write_text("profiles: {}\nprojects: {}\n", encoding="utf-8")
    repo = make_repo(tmp_path / "code" / "depot")
    stdout = io.StringIO()

    code = run(
        ["project", "--config", str(config_path), "--json", "add", "--input", "-"],
        environ={"HOME": str(tmp_path)},
        stdin=io.StringIO(
            json.dumps(
                {
                    "name": "depot",
                    "source": {"kind": "local", "path": str(repo)},
                    "setup_cmd": "make setup",
                }
            )
        ),
        stdout=stdout,
        stderr=io.StringIO(),
    )

    assert code == 0
    data = json.loads(stdout.getvalue())["data"]
    assert data == {
        "name": "depot",
        "repo": str(repo.resolve()),
        "worktree_root": str((tmp_path / "workspaces" / "depot").resolve()),
        "setup_cmd": "make setup",
        "dev_cmd": None,
        "archive_cmd": None,
        "single_instance": True,
    }
