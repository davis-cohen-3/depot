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


SEED_MODES = ("arg", "send_keys")
ORIENT_MODES = ("hook", "seed", "none")
PROMPT = "{prompt}"


def _prompt_positions_are_unquoted(template: str) -> bool:
    # A seeded prompt is shlex.quote()'d into {prompt}; that is shell-safe ONLY in
    # an unquoted position. A template that wraps {prompt} in quotes (e.g.
    # `claude "{prompt}"`) inverts the quoting into an injection vector, so every
    # occurrence must sit outside single/double quotes.
    i, n = 0, len(template)
    in_single = in_double = False
    while i < n:
        if template.startswith(PROMPT, i):
            if in_single or in_double:
                return False
            i += len(PROMPT)
            continue
        ch = template[i]
        if in_single:
            in_single = ch != "'"
        elif in_double:
            if ch == "\\":
                i += 1
            else:
                in_double = ch != '"'
        elif ch == "\\":
            i += 1
        elif ch == "'":
            in_single = True
        elif ch == '"':
            in_double = True
        i += 1
    return True


@dataclass(frozen=True)
class Profile:
    name: str
    launch: str
    seed_via: str = "arg"
    agent: bool = True
    provider: str | None = None
    orient_via: str | None = None

    def __post_init__(self) -> None:
        provider = self.provider or (self.name if self.agent else None)
        orient_via = self.orient_via
        if orient_via is None:
            if not self.agent:
                orient_via = "none"
            elif provider == "claude":
                orient_via = "hook"
            else:
                orient_via = "seed"
        if orient_via not in ORIENT_MODES:
            raise ValueError(
                f"profile {self.name!r}: orient_via must be one of {ORIENT_MODES}, "
                f"got {orient_via!r}"
            )
        object.__setattr__(self, "provider", provider)
        object.__setattr__(self, "orient_via", orient_via)

    @classmethod
    def from_dict(cls, name: str, data: dict) -> "Profile":
        launch = data.get("launch", "")
        if not launch.strip():
            raise ValueError(f"profile {name!r}: launch must be a non-empty command template")
        seed_via = data.get("seed_via", "arg")
        if seed_via not in SEED_MODES:
            raise ValueError(
                f"profile {name!r}: seed_via must be one of {SEED_MODES}, got {seed_via!r}"
            )
        if seed_via == "send_keys" and PROMPT in launch:
            raise ValueError(
                f"profile {name!r}: send_keys profiles launch bare — remove {{prompt}}"
            )
        if seed_via == "arg" and not _prompt_positions_are_unquoted(launch):
            raise ValueError(
                f"profile {name!r}: {{prompt}} must sit in an unquoted position — the seeded "
                f"prompt is already shell-quoted, and wrapping it in quotes reopens shell injection"
            )
        return cls(
            name=name,
            launch=launch,
            seed_via=seed_via,
            agent=bool(data.get("agent", True)),
            provider=data.get("provider"),
            orient_via=data.get("orient_via"),
        )


def load_profiles(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, Profile]:
    raw = yaml.safe_load(config_path.read_text()) or {}
    profiles_raw = raw.get("profiles", {})
    return {name: Profile.from_dict(name, data) for name, data in profiles_raw.items()}


def load_projects(config_path: Path = DEFAULT_CONFIG_PATH) -> list[Project]:
    if not config_path.exists():
        raise FileNotFoundError(
            f"No project registry at {config_path}. "
            f"Create it with a `projects:` map (see depot/config/projects.example.yaml)."
        )
    raw = yaml.safe_load(config_path.read_text()) or {}
    projects_raw = raw.get("projects", {})
    return [Project.from_dict(name, data) for name, data in projects_raw.items()]
