from __future__ import annotations

import fcntl
import os
import re
import subprocess
import tempfile
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Annotated, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field

from depot.config import Project

_replace = os.replace


class LocalProjectSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["local"]
    path: Path


class GitHubProjectSourceInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    kind: Literal["github"]
    repository: str = Field(min_length=1)
    destination: Path


class AddProjectInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1)
    source: Annotated[
        LocalProjectSourceInput | GitHubProjectSourceInput,
        Field(discriminator="kind"),
    ]
    worktree_root: Path | None = None
    setup_cmd: str | None = None
    dev_cmd: str | None = None
    archive_cmd: str | None = None
    single_instance: bool = True


def _atomic_write(path: Path, text: str) -> None:
    descriptor, temporary_name = tempfile.mkstemp(
        dir=path.parent,
        prefix=f".{path.name}.tmp-",
    )
    temporary_path = Path(temporary_name)
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as temporary:
            temporary.write(text)
            temporary.flush()
            os.fsync(temporary.fileno())
        _replace(temporary_path, path)
    finally:
        temporary_path.unlink(missing_ok=True)


@contextmanager
def _registry_lock(config_path: Path) -> Iterator[None]:
    lock_path = config_path.with_name(f"{config_path.name}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    with lock_path.open("a+") as handle:
        fcntl.flock(handle.fileno(), fcntl.LOCK_EX)
        try:
            yield
        finally:
            fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class ProjectRegistryError(Exception):
    def __init__(self, code: str, message: str | None = None) -> None:
        super().__init__(message or code)
        self.code = code


class ProjectRegistryService:
    def __init__(
        self,
        *,
        config_path: Path,
        home: Path,
        runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    ) -> None:
        self.config_path = config_path
        self.home = home
        self.runner = runner

    @staticmethod
    def _validate_name(name: str) -> None:
        if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name) is None:
            raise ProjectRegistryError("invalid_project_name")

    def _require_available_name(self, name: str) -> None:
        self._validate_name(name)
        with _registry_lock(self.config_path):
            raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
            if name in raw.get("projects", {}):
                raise ProjectRegistryError("project_exists")

    def add(self, request: AddProjectInput) -> Project:
        if request.source.kind == "local":
            return self.add_local(
                name=request.name,
                repo=request.source.path,
                worktree_root=request.worktree_root,
                setup_cmd=request.setup_cmd,
                dev_cmd=request.dev_cmd,
                archive_cmd=request.archive_cmd,
                single_instance=request.single_instance,
            )
        return self.add_github(
            repository=request.source.repository,
            name=request.name,
            destination=request.source.destination,
            worktree_root=request.worktree_root,
            setup_cmd=request.setup_cmd,
            dev_cmd=request.dev_cmd,
            archive_cmd=request.archive_cmd,
            single_instance=request.single_instance,
        )

    def add_github(
        self,
        *,
        repository: str,
        name: str,
        destination: Path,
        worktree_root: Path | None = None,
        setup_cmd: str | None = None,
        dev_cmd: str | None = None,
        archive_cmd: str | None = None,
        single_instance: bool = True,
    ) -> Project:
        self._require_available_name(name)
        resolved_destination = destination.expanduser().resolve()
        if resolved_destination.exists():
            raise ProjectRegistryError("destination_exists")
        resolved_destination.parent.mkdir(parents=True, exist_ok=True)
        try:
            result = self.runner(
                ["gh", "repo", "clone", repository, str(resolved_destination)],
                capture_output=True,
                text=True,
            )
        except FileNotFoundError as error:
            raise ProjectRegistryError(
                "github_cli_unavailable",
                "GitHub CLI is not installed or unavailable on PATH",
            ) from error
        if result.returncode != 0:
            raise ProjectRegistryError(
                "clone_failed",
                result.stderr.strip() or result.stdout.strip() or "GitHub clone failed",
            )
        return self.add_local(
            name=name,
            repo=resolved_destination,
            worktree_root=worktree_root,
            setup_cmd=setup_cmd,
            dev_cmd=dev_cmd,
            archive_cmd=archive_cmd,
            single_instance=single_instance,
        )

    def add_local(
        self,
        *,
        name: str,
        repo: Path,
        worktree_root: Path | None = None,
        setup_cmd: str | None = None,
        dev_cmd: str | None = None,
        archive_cmd: str | None = None,
        single_instance: bool = True,
    ) -> Project:
        self._validate_name(name)
        resolved_repo = repo.resolve()
        result = subprocess.run(
            ["git", "-C", str(resolved_repo), "rev-parse", "--show-toplevel"],
            capture_output=True,
            text=True,
        )
        if result.returncode != 0 or Path(result.stdout.strip()).resolve() != resolved_repo:
            raise ProjectRegistryError("repository_invalid")
        resolved_worktree_root = (
            worktree_root.expanduser().resolve()
            if worktree_root is not None
            else (self.home / "worktrees" / name).resolve()
        )
        if resolved_worktree_root.is_relative_to(resolved_repo) or resolved_repo.is_relative_to(
            resolved_worktree_root
        ):
            raise ProjectRegistryError(
                "worktree_root_invalid",
                "the worktree root and canonical repository must not overlap",
            )
        with _registry_lock(self.config_path):
            raw = yaml.safe_load(self.config_path.read_text(encoding="utf-8")) or {}
            projects = raw.setdefault("projects", {})
            if name in projects:
                raise ProjectRegistryError("project_exists")
            resolved_worktree_root.mkdir(parents=True, exist_ok=True)
            configured: dict[str, object] = {
                "repo": str(resolved_repo),
                "worktree_root": str(resolved_worktree_root),
                "single_instance": single_instance,
            }
            if setup_cmd is not None:
                configured["setup_cmd"] = setup_cmd
            if dev_cmd is not None:
                configured["dev_cmd"] = dev_cmd
            if archive_cmd is not None:
                configured["archive_cmd"] = archive_cmd
            projects[name] = configured
            _atomic_write(self.config_path, yaml.safe_dump(raw, sort_keys=False))
        return Project(
            name=name,
            repo=resolved_repo,
            worktree_root=resolved_worktree_root,
            setup_cmd=setup_cmd,
            dev_cmd=dev_cmd,
            archive_cmd=archive_cmd,
            single_instance=single_instance,
        )


def project_data(project: Project) -> dict[str, object]:
    return {
        "name": project.name,
        "repo": str(project.repo),
        "worktree_root": str(project.worktree_root),
        "setup_cmd": project.setup_cmd,
        "dev_cmd": project.dev_cmd,
        "archive_cmd": project.archive_cmd,
        "single_instance": project.single_instance,
    }
