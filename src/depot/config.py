"""Machine-local project and opaque session-launcher configuration."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

import yaml

DEFAULT_CONFIG_PATH = Path.home() / ".config" / "depot" / "projects.yaml"

SessionKind = Literal["agent", "terminal"]
LAUNCH_KINDS: tuple[SessionKind, ...] = ("agent", "terminal")


def coerce_kind(value: str | None) -> SessionKind | None:
    """Narrow human-editable kind text (a tmux option, a legacy row) to a Depot kind."""
    if value == "agent":
        return "agent"
    if value == "terminal":
        return "terminal"
    return None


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
    def from_dict(cls, name: str, data: dict[str, Any]) -> "Project":
        return cls(
            name=name,
            repo=Path(data["repo"]).expanduser(),
            worktree_root=Path(data["worktree_root"]).expanduser(),
            setup_cmd=data.get("setup_cmd"),
            dev_cmd=data.get("dev_cmd"),
            archive_cmd=data.get("archive_cmd"),
            single_instance=bool(data.get("single_instance", True)),
        )


@dataclass(frozen=True)
class LaunchPreset:
    """A named opaque process recipe; Depot never interprets its command."""

    name: str
    launch: str
    provider: str | None = None
    kind: SessionKind = "agent"

    @classmethod
    def from_dict(cls, name: str, data: dict[str, Any]) -> "LaunchPreset":
        launch = data.get("launch", "")
        if not isinstance(launch, str) or not launch.strip():
            raise ValueError(f"launcher {name!r}: launch must be a non-empty command")
        kind = data.get("kind", "agent")
        if kind not in LAUNCH_KINDS:
            raise ValueError(f"launcher {name!r}: kind must be one of {LAUNCH_KINDS}, got {kind!r}")
        provider = data.get("provider")
        if provider is not None and not isinstance(provider, str):
            raise ValueError(f"launcher {name!r}: provider must be a string or null")
        return cls(name=name, launch=launch.strip(), provider=provider, kind=kind)


def _read(config_path: Path) -> dict[str, Any]:
    return yaml.safe_load(config_path.read_text()) or {}


def load_projects(config_path: Path = DEFAULT_CONFIG_PATH) -> list[Project]:
    if not config_path.exists():
        raise FileNotFoundError(
            f"No project registry at {config_path}. "
            f"Create it with a `projects:` map (see config/projects.example.yaml)."
        )
    projects_raw = _read(config_path).get("projects", {})
    return [Project.from_dict(name, data) for name, data in projects_raw.items()]


def load_launchers(config_path: Path = DEFAULT_CONFIG_PATH) -> dict[str, LaunchPreset]:
    if not config_path.exists():
        return {}
    launchers_raw = _read(config_path).get("launchers", {})
    return {name: LaunchPreset.from_dict(name, data) for name, data in launchers_raw.items()}


def launcher_migration_warning(config_path: Path = DEFAULT_CONFIG_PATH) -> str | None:
    """A machine still on the pre-cutover `profiles:` schema silently gets zero launchers.

    Returned as a message (logged once at daemon startup) instead of raising: the tree, files,
    and dev apps still work without launchers, so boot must not fail — but nothing can launch
    until the config is migrated by hand. For the same reason this never raises: a malformed
    registry (likely mid-hand-edit) keeps failing per-request exactly as before instead of
    turning the boot-time warning into a boot failure.
    """
    if not config_path.exists():
        return None
    try:
        data = _read(config_path)
    except (OSError, yaml.YAMLError):
        return None
    if not isinstance(data, dict):
        return None
    if "profiles" in data and "launchers" not in data:
        return (
            f"{config_path} defines `profiles:` but no `launchers:`; the control plane reads "
            "only `launchers:`, so the launch picker will be empty. Migrate each profile to an "
            "explicit launcher command — see agent_docs/configuration.md."
        )
    return None


_KNOWN_TOP_LEVEL_KEYS = frozenset({"launchers", "projects"})
_KNOWN_PROJECT_KEYS = frozenset(
    {"repo", "worktree_root", "setup_cmd", "dev_cmd", "archive_cmd", "single_instance"}
)
_KNOWN_LAUNCHER_KEYS = frozenset({"launch", "provider", "kind"})


def registry_lint(config_path: Path = DEFAULT_CONFIG_PATH) -> tuple[str, ...]:
    """Name every registry key the parser silently drops, so schema drift is visible.

    Best-effort like `launcher_migration_warning`: unreadable or malformed registries
    return no lint — load-time errors already cover those.
    """
    if not config_path.exists():
        return ()
    try:
        data = _read(config_path)
    except (OSError, yaml.YAMLError):
        return ()
    if not isinstance(data, dict):
        return ()
    warnings: list[str] = []
    for key in data:
        if key in _KNOWN_TOP_LEVEL_KEYS:
            continue
        if key == "profiles" and "launchers" not in data:
            continue  # the migration warning owns the profiles-only case
        warnings.append(f"top-level key {key!r} is ignored by the control plane")
    for section, known in (("launchers", _KNOWN_LAUNCHER_KEYS), ("projects", _KNOWN_PROJECT_KEYS)):
        entries = data.get(section)
        if not isinstance(entries, dict):
            continue
        for name, entry in entries.items():
            if not isinstance(entry, dict):
                continue
            ignored = sorted(set(entry) - known)
            if ignored:
                warnings.append(f"{section}.{name}: ignored keys: {', '.join(ignored)}")
    return tuple(warnings)
