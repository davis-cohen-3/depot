from __future__ import annotations

import subprocess
from pathlib import Path

import pytest
import yaml

from depot.project_registry import ProjectRegistryError, ProjectRegistryService


def make_repo(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-q",
            "-m",
            "init",
        ],
        check=True,
    )
    return path


def test_add_local_persists_project_and_dev_app_configuration(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("projects: {}\nlaunchers: {}\n")
    repo = make_repo(tmp_path / "code" / "depot")
    root = tmp_path / "managed-worktrees"

    project = ProjectRegistryService(config_path=config, home=tmp_path).add_local(
        name="depot", repo=repo, worktree_root=root, dev_cmd="make dev", single_instance=False
    )

    assert project.repo == repo.resolve()
    assert project.dev_cmd == "make dev"
    assert project.single_instance is False
    assert yaml.safe_load(config.read_text())["projects"]["depot"] == {
        "repo": str(repo.resolve()),
        "worktree_root": str(root.resolve()),
        "single_instance": False,
        "dev_cmd": "make dev",
    }


def test_legacy_setup_and_archive_fields_are_not_persisted(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("projects: {}\n")
    repo = make_repo(tmp_path / "repo")

    project = ProjectRegistryService(config_path=config, home=tmp_path).add_local(
        name="depot", repo=repo
    )

    assert project.dev_cmd is None
    persisted = yaml.safe_load(config.read_text())["projects"]["depot"]
    assert "setup_cmd" not in persisted
    assert "archive_cmd" not in persisted


def test_duplicate_and_invalid_project_names_are_rejected_without_mutation(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("projects: {}\n")
    first = make_repo(tmp_path / "first")
    second = make_repo(tmp_path / "second")
    service = ProjectRegistryService(config_path=config, home=tmp_path)
    service.add_local(name="depot", repo=first)
    before = config.read_bytes()

    with pytest.raises(ProjectRegistryError, match="project_exists"):
        service.add_local(name="depot", repo=second)
    with pytest.raises(ProjectRegistryError, match="invalid_project_name"):
        service.add_local(name="../escape", repo=second)
    assert config.read_bytes() == before


def test_repository_and_worktree_root_safety_checks(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("projects: {}\n")
    service = ProjectRegistryService(config_path=config, home=tmp_path)
    source = tmp_path / "notes"
    source.mkdir()

    with pytest.raises(ProjectRegistryError) as invalid:
        service.add_local(name="notes", repo=source)
    assert invalid.value.code == "repository_invalid"

    repo = make_repo(tmp_path / "repo")
    with pytest.raises(ProjectRegistryError) as overlap:
        service.add_local(name="depot", repo=repo, worktree_root=repo / "worktrees")
    assert overlap.value.code == "worktree_root_invalid"


def test_github_clone_is_registered_only_after_success(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("projects: {}\n")
    destination = tmp_path / "clone"
    commands: list[list[str]] = []

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        commands.append(command)
        make_repo(destination)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    project = ProjectRegistryService(config_path=config, home=tmp_path, runner=runner).add_github(
        repository="owner/depot", name="depot", destination=destination
    )

    assert commands == [["gh", "repo", "clone", "owner/depot", str(destination)]]
    assert project.name == "depot"


def test_github_clone_failure_does_not_mutate_registry(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"
    config.write_text("projects: {}\n")
    before = config.read_bytes()

    def runner(command: list[str], **_: object) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(command, 1, stdout="", stderr="auth failed")

    with pytest.raises(ProjectRegistryError, match="auth failed"):
        ProjectRegistryService(config_path=config, home=tmp_path, runner=runner).add_github(
            repository="owner/private", name="private", destination=tmp_path / "clone"
        )
    assert config.read_bytes() == before
