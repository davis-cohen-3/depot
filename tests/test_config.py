from pathlib import Path

import pytest

from depot.config import Project, load_projects

EXAMPLE = Path(__file__).parent.parent / "config" / "projects.example.yaml"


def test_example_registry_parses() -> None:
    projects = load_projects(EXAMPLE)
    assert [p.name for p in projects] == ["smoke-screen", "melting-v1", "melting-v2", "harness"]


def test_example_registry_fields() -> None:
    by_name = {p.name: p for p in load_projects(EXAMPLE)}
    smoke = by_name["smoke-screen"]
    assert smoke.single_instance is True
    assert smoke.repo.is_absolute()  # ~ expanded
    melting = by_name["melting-v1"]
    assert melting.single_instance is False
    harness = by_name["harness"]
    assert harness.dev_cmd is None
    assert harness.single_instance is True  # default


def test_missing_registry_raises() -> None:
    with pytest.raises(FileNotFoundError):
        load_projects(Path("/nonexistent/projects.yaml"))


def test_project_defaults() -> None:
    p = Project.from_dict("x", {"repo": "~/r", "worktree_root": "~/w"})
    assert p.setup_cmd is None and p.dev_cmd is None and p.archive_cmd is None
    assert p.single_instance is True
