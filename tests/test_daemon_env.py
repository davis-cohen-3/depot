from __future__ import annotations

from pathlib import Path

import pytest

from depot.daemon.env import resolve_env


def test_default_env_is_prod() -> None:
    env = resolve_env({})

    assert env.name == "prod"
    assert env.socket == "depot"
    assert env.port == 33768
    assert env.state_dir == Path.home() / ".local" / "state" / "depot"


def test_dev_env_shifts_socket_port_and_state_dir() -> None:
    env = resolve_env({"DEPOT_ENV": "dev"})

    assert env.name == "dev"
    assert env.socket == "depot-dev"
    assert env.port == 33769
    assert env.state_dir == Path.home() / ".local" / "state" / "depot-dev"


def test_explicit_prod_matches_default() -> None:
    assert resolve_env({"DEPOT_ENV": "prod"}) == resolve_env({})


def test_empty_depot_env_is_treated_as_unset() -> None:
    assert resolve_env({"DEPOT_ENV": ""}) == resolve_env({})


def test_invalid_depot_env_raises() -> None:
    with pytest.raises(ValueError, match="DEPOT_ENV"):
        resolve_env({"DEPOT_ENV": "staging"})


def test_explicit_state_dir_overrides_the_environment_default(tmp_path: Path) -> None:
    env = resolve_env({"DEPOT_ENV": "dev", "DEPOT_STATE_DIR": str(tmp_path)})

    assert env.state_dir == tmp_path


def test_explicit_config_path_is_resolved_from_environment(tmp_path: Path) -> None:
    config = tmp_path / "projects.yaml"

    env = resolve_env({"DEPOT_CONFIG_PATH": str(config)})

    assert env.config_path == config


def test_allowlists_are_local_only_without_ts_host() -> None:
    env = resolve_env({"DEPOT_ENV": "dev"})

    assert env.allowed_origins == frozenset({"http://localhost:33769", "http://127.0.0.1:33769"})
    assert env.allowed_hosts == frozenset({"localhost:33769", "127.0.0.1:33769"})


def test_ts_host_joins_allowlists() -> None:
    env = resolve_env({"DEPOT_TS_HOST": "mac.tail1234.ts.net"})

    assert "https://mac.tail1234.ts.net" in env.allowed_origins
    assert "mac.tail1234.ts.net" in env.allowed_hosts
    assert "http://localhost:33768" in env.allowed_origins


def test_ntfy_defaults_to_disabled_with_hosted_server() -> None:
    env = resolve_env({})

    assert env.ntfy_topic is None
    assert env.ntfy_server == "https://ntfy.sh"


def test_ntfy_topic_and_server_come_from_env() -> None:
    env = resolve_env(
        {"DEPOT_NTFY_TOPIC": "depot-secret-abc", "DEPOT_NTFY_SERVER": "https://push.example"}
    )

    assert env.ntfy_topic == "depot-secret-abc"
    assert env.ntfy_server == "https://push.example"
