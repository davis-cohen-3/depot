import io
import json
import plistlib
import subprocess
from pathlib import Path

from depot.cli import run
from depot.install import (
    InstallResult,
    install_launch_agent,
    read_launch_agent_environment,
    render_launch_agent,
)


def test_launch_agent_is_rendered_from_current_machine_paths(tmp_path: Path) -> None:
    project_root = tmp_path / "Depot & worktree"
    project_root.mkdir()
    home = tmp_path / "home"
    uv_path = Path("/opt/homebrew/bin/uv")

    rendered = render_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value="/opt/homebrew/bin:/usr/bin:/bin",
    )

    plist = plistlib.loads(rendered)
    assert plist["Label"] == "com.depot.daemon"
    assert plist["ProgramArguments"] == [
        str(uv_path),
        "run",
        "--project",
        str(project_root),
        "python",
        "-m",
        "depot.daemon",
    ]
    assert plist["WorkingDirectory"] == str(project_root)
    assert plist["EnvironmentVariables"] == {
        "DEPOT_ENV": "prod",
        "PATH": "/opt/homebrew/bin:/usr/bin:/bin",
    }
    assert plist["RunAtLoad"] is True
    assert plist["KeepAlive"] is True
    assert plist["StandardOutPath"] == str(home / ".local/state/depot/daemon.log")
    assert plist["StandardErrorPath"] == str(home / ".local/state/depot/daemon.err.log")


def test_launch_agent_carries_explicit_config_path(tmp_path: Path) -> None:
    project_root = tmp_path / "depot"
    project_root.mkdir()
    config_path = tmp_path / "config" / "projects.yaml"

    rendered = render_launch_agent(
        project_root=project_root,
        uv_path=Path("/usr/bin/uv"),
        home=tmp_path / "home",
        path_value="/usr/bin:/bin",
        config_path=config_path,
        ts_host="mac.tail1234.ts.net",
    )

    plist = plistlib.loads(rendered)
    assert plist["EnvironmentVariables"]["DEPOT_CONFIG_PATH"] == str(config_path)
    assert plist["EnvironmentVariables"]["DEPOT_TS_HOST"] == "mac.tail1234.ts.net"


def test_first_install_writes_plist_and_bootstraps_service(tmp_path: Path) -> None:
    project_root = tmp_path / "depot"
    project_root.mkdir()
    uv_path = tmp_path / "bin" / "uv"
    uv_path.parent.mkdir()
    uv_path.write_text("#!/bin/sh\n")
    uv_path.chmod(0o755)
    home = tmp_path / "home"
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        returncode = 1 if command[1] == "print" else 0
        return subprocess.CompletedProcess(command, returncode, stdout="", stderr="")

    result = install_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value="/usr/bin:/bin",
        uid=501,
        runner=runner,
    )

    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    assert result.plist_path == plist_path
    assert result.action == "bootstrapped"
    assert result.changed is True
    assert plistlib.loads(plist_path.read_bytes())["WorkingDirectory"] == str(project_root)
    assert (home / ".local" / "state" / "depot").is_dir()
    assert calls == [
        ["launchctl", "print", "gui/501/com.depot.daemon"],
        ["launchctl", "bootstrap", "gui/501", str(plist_path)],
    ]


def test_repeat_install_preserves_plist_and_kickstarts_service(tmp_path: Path) -> None:
    project_root = tmp_path / "depot"
    project_root.mkdir()
    uv_path = tmp_path / "uv"
    uv_path.write_text("#!/bin/sh\n")
    uv_path.chmod(0o755)
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(
        render_launch_agent(
            project_root=project_root,
            uv_path=uv_path,
            home=home,
            path_value="/usr/bin:/bin",
        )
    )
    before_mtime = plist_path.stat().st_mtime_ns
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    result = install_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value="/usr/bin:/bin",
        uid=501,
        runner=runner,
    )

    assert result.changed is False
    assert result.action == "kickstarted"
    assert plist_path.stat().st_mtime_ns == before_mtime
    assert calls == [
        ["launchctl", "print", "gui/501/com.depot.daemon"],
        ["launchctl", "kickstart", "-k", "gui/501/com.depot.daemon"],
    ]


def test_repeat_install_preserves_machine_specific_tailscale_host(tmp_path: Path) -> None:
    project_root = tmp_path / "depot"
    project_root.mkdir()
    uv_path = tmp_path / "uv"
    uv_path.write_text("#!/bin/sh\n")
    uv_path.chmod(0o755)
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(
        render_launch_agent(
            project_root=project_root,
            uv_path=uv_path,
            home=home,
            path_value="/usr/bin:/bin",
            ts_host="mac.tail1234.ts.net",
        )
    )

    result = install_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value="/usr/bin:/bin",
        uid=501,
        runner=lambda command, **kwargs: subprocess.CompletedProcess(command, 0),
    )

    assert result.changed is False
    installed = plistlib.loads(plist_path.read_bytes())
    assert installed["EnvironmentVariables"]["DEPOT_TS_HOST"] == "mac.tail1234.ts.net"


def test_changed_loaded_service_is_rebootstrapped(tmp_path: Path) -> None:
    project_root = tmp_path / "new-depot"
    project_root.mkdir()
    uv_path = tmp_path / "uv"
    uv_path.write_text("#!/bin/sh\n")
    uv_path.chmod(0o755)
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(b"old definition")
    calls = []

    def runner(command, **kwargs):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout="", stderr="")

    result = install_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value="/usr/bin:/bin",
        uid=501,
        runner=runner,
    )

    assert result.changed is True
    assert result.action == "rebootstrapped"
    assert calls == [
        ["launchctl", "print", "gui/501/com.depot.daemon"],
        ["launchctl", "bootout", "gui/501/com.depot.daemon"],
        ["launchctl", "bootstrap", "gui/501", str(plist_path)],
    ]


def test_changed_loaded_service_retries_bootstrap_release_race(tmp_path: Path) -> None:
    project_root = tmp_path / "depot"
    project_root.mkdir()
    uv_path = tmp_path / "uv"
    uv_path.write_text("#!/bin/sh\n")
    uv_path.chmod(0o755)
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(b"old definition")
    bootstrap_attempts = 0

    def runner(command, **kwargs):
        nonlocal bootstrap_attempts
        if command[1] == "bootstrap":
            bootstrap_attempts += 1
            returncode = 5 if bootstrap_attempts == 1 else 0
        else:
            returncode = 0
        return subprocess.CompletedProcess(command, returncode, stdout="", stderr="busy")

    result = install_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value="/usr/bin:/bin",
        uid=501,
        runner=runner,
        sleeper=lambda _: None,
    )

    assert result.action == "rebootstrapped"
    assert bootstrap_attempts == 2


def test_install_cli_routes_machine_paths_and_emits_json(tmp_path: Path) -> None:
    project_root = tmp_path / "depot"
    project_root.mkdir()
    real_uv_path = tmp_path / "Cellar" / "uv" / "0.10.0" / "bin" / "uv"
    real_uv_path.parent.mkdir(parents=True)
    real_uv_path.write_text("#!/bin/sh\n")
    real_uv_path.chmod(0o755)
    uv_path = tmp_path / "uv"
    uv_path.symlink_to(real_uv_path)
    config = tmp_path / "projects.yaml"
    config.write_text("profiles: {}\nprojects: {}\n")
    home = tmp_path / "home"
    captured = {}

    def installer(**kwargs):
        captured.update(kwargs)
        return InstallResult(
            plist_path=home / "Library/LaunchAgents/com.depot.daemon.plist",
            action="bootstrapped",
            changed=True,
        )

    stdout = io.StringIO()
    exit_code = run(
        [
            "install",
            "--project-root",
            str(project_root),
            "--uv",
            str(uv_path),
            "--config",
            str(config),
            "--json",
        ],
        environ={"HOME": str(home), "PATH": "/usr/bin:/bin"},
        stdin=io.StringIO(),
        stdout=stdout,
        stderr=io.StringIO(),
        installer=installer,
    )

    assert exit_code == 0
    assert captured["project_root"] == project_root.resolve()
    assert captured["uv_path"] == uv_path
    assert captured["home"] == home
    assert captured["path_value"] == "/usr/bin:/bin"
    assert captured["config_path"] == config.resolve()
    assert json.loads(stdout.getvalue()) == {
        "ok": True,
        "data": {
            "plist_path": str(home / "Library/LaunchAgents/com.depot.daemon.plist"),
            "action": "bootstrapped",
            "changed": True,
        },
    }


def test_installed_depot_dispatches_install_without_opening_tui(tmp_path: Path) -> None:
    result = subprocess.run(
        [
            "uv",
            "run",
            "depot",
            "install",
            "--project-root",
            str(tmp_path),
            "--config",
            str(tmp_path / "missing.yaml"),
            "--json",
        ],
        capture_output=True,
        text=True,
        timeout=5,
    )

    assert result.returncode == 1
    assert "config_missing" in result.stderr


def test_make_install_is_one_explicit_setup_workflow() -> None:
    root = Path(__file__).resolve().parents[1]

    result = subprocess.run(
        ["make", "-n", "install"],
        cwd=root,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0, result.stderr
    commands = result.stdout
    assert "uv sync" in commands
    assert "npm install" in commands
    assert "npm run build" in commands
    assert "uv run depot install --project-root" in commands
    assert "./scripts/serve-setup.sh" in commands
    assert "uv run depot doctor" in commands
    command_lines = [line.strip().lower() for line in commands.splitlines()]
    assert not any(line == "claude" or line.startswith("claude ") for line in command_lines)
    assert not any(line == "codex" or line.startswith("codex ") for line in command_lines)


def test_launch_agent_environment_round_trips_the_rendered_plist(tmp_path: Path) -> None:
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(
        render_launch_agent(
            project_root=tmp_path,
            uv_path=tmp_path / "uv",
            home=home,
            path_value="/usr/bin:/bin",
            ts_host="mac.tail1234.ts.net",
            ts_owner_login="owner@example.com",
        )
    )

    environment = read_launch_agent_environment(home)

    assert environment["DEPOT_TS_HOST"] == "mac.tail1234.ts.net"
    assert environment["DEPOT_TS_OWNER_LOGIN"] == "owner@example.com"
    assert environment["DEPOT_ENV"] == "prod"


def test_launch_agent_environment_is_empty_when_absent_or_unreadable(tmp_path: Path) -> None:
    home = tmp_path / "home"

    assert read_launch_agent_environment(home) == {}

    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)
    plist_path.write_bytes(b"this is not a plist")

    assert read_launch_agent_environment(home) == {}


def test_launch_agent_environment_is_empty_for_a_valid_plist_of_the_wrong_shape(
    tmp_path: Path,
) -> None:
    home = tmp_path / "home"
    plist_path = home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"
    plist_path.parent.mkdir(parents=True)

    for payload in (
        ["not", "a", "dict"],
        {"EnvironmentVariables": ["not", "a", "dict"]},
        {"EnvironmentVariables": "nope"},
        {"EnvironmentVariables": {"DEPOT_TS_HOST": ["nested"]}},
    ):
        plist_path.write_bytes(plistlib.dumps(payload))

        assert read_launch_agent_environment(home) == {}
