from pathlib import Path

import pytest
import yaml

from depot.config import Profile, load_profiles, load_projects, Project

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


def test_example_registry_parses_profiles() -> None:
    profiles = load_profiles(EXAMPLE)
    assert "claude" in profiles
    assert profiles["claude"].seed_via == "arg"
    assert "{prompt}" in profiles["claude"].launch


def test_missing_registry_raises_pointing_at_the_tracked_example() -> None:
    with pytest.raises(FileNotFoundError, match=r"see config/projects\.example\.yaml"):
        load_projects(Path("/nonexistent/projects.yaml"))


def test_project_defaults() -> None:
    p = Project.from_dict("x", {"repo": "~/r", "worktree_root": "~/w"})
    assert p.setup_cmd is None and p.dev_cmd is None and p.archive_cmd is None
    assert p.single_instance is True


def write_config(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "projects.yaml"
    path.write_text(text)
    return path


def test_registry_without_profiles_loads_empty(tmp_path: Path) -> None:
    path = write_config(tmp_path, "projects: {}\n")

    assert load_profiles(path) == {}


def test_profiles_parse_launch_and_seed_via(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        "profiles:\n"
        "  claude:\n"
        "    launch: claude {prompt}\n"
        "    seed_via: arg\n"
        "  codex:\n"
        "    launch: codex\n"
        "    seed_via: send_keys\n",
    )

    profiles = load_profiles(path)

    assert profiles == {
        "claude": Profile(name="claude", launch="claude {prompt}", seed_via="arg"),
        "codex": Profile(name="codex", launch="codex", seed_via="send_keys"),
    }


def test_seed_via_defaults_to_arg(tmp_path: Path) -> None:
    path = write_config(tmp_path, "profiles:\n  claude:\n    launch: claude {prompt}\n")

    assert load_profiles(path)["claude"].seed_via == "arg"


def test_agent_defaults_to_true_and_can_be_disabled(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        "profiles:\n"
        "  claude:\n"
        "    launch: claude {prompt}\n"
        "  shell:\n"
        "    launch: zsh\n"
        "    agent: false\n",
    )

    profiles = load_profiles(path)

    assert profiles["claude"].agent is True
    assert profiles["shell"].agent is False


def test_profile_orientation_defaults_are_provider_neutral(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        yaml.safe_dump(
            {
                "profiles": {
                    "claude": {"launch": "claude {prompt}"},
                    "codex": {"launch": "codex", "seed_via": "send_keys"},
                    "kimi": {"launch": "kimi {prompt}"},
                    "shell": {"launch": "zsh", "agent": False},
                }
            }
        ),
    )

    profiles = load_profiles(path)

    assert profiles["claude"].provider == "claude"
    assert profiles["claude"].orient_via == "hook"
    assert profiles["codex"].orient_via == "seed"
    assert profiles["kimi"].orient_via == "seed"
    assert profiles["shell"].orient_via == "none"


def test_invalid_orient_via_is_rejected(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        "profiles:\n  bad:\n    launch: x\n    orient_via: telepathy\n",
    )

    with pytest.raises(ValueError, match="telepathy"):
        load_profiles(path)


def test_invalid_seed_via_is_rejected(tmp_path: Path) -> None:
    path = write_config(tmp_path, "profiles:\n  bad:\n    launch: x\n    seed_via: telepathy\n")

    with pytest.raises(ValueError, match="telepathy"):
        load_profiles(path)


@pytest.mark.parametrize(
    "template",
    [
        "claude {prompt}",
        "claude --resume {prompt}",
        "claude {prompt} --json",
        "claude",
        "run {prompt} && done {prompt}",
    ],
)
def test_arg_template_with_unquoted_prompt_is_accepted(tmp_path: Path, template: str) -> None:
    path = write_config(tmp_path, yaml.safe_dump({"profiles": {"p": {"launch": template}}}))

    assert load_profiles(path)["p"].launch == template


@pytest.mark.parametrize(
    "template",
    [
        'claude "{prompt}"',
        "claude '{prompt}'",
        'claude "prefix {prompt} suffix"',
        "claude 'a {prompt} b'",
        'claude "{prompt}',
        'claude \\{prompt} "{prompt}"',
    ],
)
def test_arg_template_with_quoted_prompt_is_rejected(tmp_path: Path, template: str) -> None:
    path = write_config(tmp_path, yaml.safe_dump({"profiles": {"bad": {"launch": template}}}))

    with pytest.raises(ValueError, match="unquoted"):
        load_profiles(path)


def test_send_keys_profile_with_prompt_placeholder_is_rejected(tmp_path: Path) -> None:
    path = write_config(
        tmp_path,
        "profiles:\n  bad:\n    launch: codex {prompt}\n    seed_via: send_keys\n",
    )

    with pytest.raises(ValueError, match="send_keys"):
        load_profiles(path)


def test_blank_launch_is_rejected(tmp_path: Path) -> None:
    path = write_config(tmp_path, "profiles:\n  bad:\n    launch: '  '\n")

    with pytest.raises(ValueError, match="launch"):
        load_profiles(path)
