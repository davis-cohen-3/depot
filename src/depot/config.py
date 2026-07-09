"""Project registry — the list of repos Depot knows how to manage."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "depot" / "projects.yaml"


@dataclass(frozen=True)
class Project:
    name: str
    repo: Path
    worktree_root: Path
    setup_cmd: str | None = None
    dev_cmd: str | None = None
    archive_cmd: str | None = None
    single_instance: bool = True

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "Project":
        return cls(
            name=name,
            repo=Path(data["repo"]).expanduser(),
            worktree_root=Path(data["worktree_root"]).expanduser(),
            setup_cmd=data.get("setup_cmd"),
            dev_cmd=data.get("dev_cmd"),
            archive_cmd=data.get("archive_cmd"),
            single_instance=data.get("single_instance", True),
        )


def load_projects(config_path: Path = DEFAULT_CONFIG_PATH) -> list[Project]:
    if not config_path.exists():
        raise FileNotFoundError(
            f"No project registry at {config_path}. "
            f"Create it with a `projects:` map (see depot/config/projects.example.yaml)."
        )
    raw = yaml.safe_load(config_path.read_text()) or {}
    projects_raw = raw.get("projects", {})
    return [Project.from_dict(name, data) for name, data in projects_raw.items()]
