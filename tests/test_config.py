from __future__ import annotations

from pathlib import Path

import pytest
import yaml

from depot.config import LaunchPreset, Project, load_launchers, load_projects

EXAMPLE = Path(__file__).parent.parent / "config" / "projects.example.yaml"


def test_example_registry_parses_projects() -> None:
    projects = load_projects(EXAMPLE)
    assert [project.name for project in projects] == [
        "smoke-screen",
        "melting-v1",
        "melting-v2",
        "harness",
    ]


def test_project_model_keeps_only_operational_fields() -> None:
    project = Project.from_dict(
        "x",
        {
            "repo": "~/r",
            "worktree_root": "~/w",
            "setup_cmd": "touch should-not-run",
            "archive_cmd": "touch should-not-run",
        },
    )
    assert project.dev_cmd is None
    assert not hasattr(project, "setup_cmd")
    assert not hasattr(project, "archive_cmd")
    assert project.single_instance is True


def write_config(tmp_path: Path, data: object) -> Path:
    path = tmp_path / "projects.yaml"
    path.write_text(yaml.safe_dump(data))
    return path


def test_launchers_are_opaque_and_do_not_require_prompt_placeholders(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        {
            "launchers": {
                "native": {"launch": "agent {literal}", "provider": "local", "kind": "agent"},
                "shell": {"launch": "zsh", "kind": "terminal"},
            }
        },
    )

    assert load_launchers(path) == {
        "native": LaunchPreset("native", "agent {literal}", "local", "agent"),
        "shell": LaunchPreset("shell", "zsh", None, "terminal"),
    }


@pytest.mark.parametrize("payload", [{"launch": ""}, {"launch": "x", "kind": "unknown"}])
def test_invalid_launchers_are_rejected(tmp_path: Path, payload: dict[str, object]) -> None:
    path = write_config(tmp_path, {"launchers": {"bad": payload}})

    with pytest.raises(ValueError, match="launcher"):
        load_launchers(path)


def test_missing_registry_raises_with_example_hint() -> None:
    with pytest.raises(FileNotFoundError, match=r"see config/projects\.example\.yaml"):
        load_projects(Path("/nonexistent/projects.yaml"))


def test_missing_launcher_map_is_empty(tmp_path: Path) -> None:
    assert load_launchers(write_config(tmp_path, {"projects": {}})) == {}
