import os
import plistlib
import subprocess
import tempfile
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class InstallResult:
    plist_path: Path
    action: str
    changed: bool


def _bootstrap_launch_agent(
    *,
    domain: str,
    plist_path: Path,
    runner: Callable[..., subprocess.CompletedProcess[str]],
    sleeper: Callable[[float], None],
    attempts: int = 5,
) -> None:
    command = ["launchctl", "bootstrap", domain, str(plist_path)]
    last_result = None
    for attempt in range(attempts):
        last_result = runner(command, capture_output=True, text=True)
        if last_result.returncode == 0:
            return
        if attempt + 1 < attempts:
            sleeper(0.1)
    assert last_result is not None
    raise subprocess.CalledProcessError(
        last_result.returncode,
        command,
        output=last_result.stdout,
        stderr=last_result.stderr,
    )


def launch_agent_path(home: Path) -> Path:
    return home / "Library" / "LaunchAgents" / "com.depot.daemon.plist"


def read_launch_agent_environment(home: Path) -> dict[str, str]:
    """The installed daemon's `EnvironmentVariables`, or `{}` when there is nothing to read.

    The machine-specific Tailscale identity lives only here once `serve-setup` has written it,
    so this is how a process outside launchd (a reinstall, `depot doctor`) learns it.
    """
    plist_path = launch_agent_path(home)
    if not plist_path.is_file():
        return {}
    try:
        installed = plistlib.loads(plist_path.read_bytes())
    except (plistlib.InvalidFileException, ValueError, OSError):
        return {}
    # A hand-edited plist can parse fine and still be the wrong shape. This reader is the
    # only thing between that file and `depot doctor`, so it stays total: no shape reaches
    # a caller as an exception.
    if not isinstance(installed, dict):
        return {}
    environment = installed.get("EnvironmentVariables")
    if not isinstance(environment, dict):
        return {}
    return {
        str(key): str(value)
        for key, value in environment.items()
        if isinstance(value, (str, int, float))
    }


def render_launch_agent(
    *,
    project_root: Path,
    uv_path: Path,
    home: Path,
    path_value: str,
    config_path: Path | None = None,
    ts_host: str | None = None,
    ts_owner_login: str | None = None,
) -> bytes:
    state_dir = home / ".local" / "state" / "depot"
    environment = {
        "DEPOT_ENV": "prod",
        "PATH": path_value,
    }
    if config_path is not None:
        environment["DEPOT_CONFIG_PATH"] = str(config_path)
    if ts_host is not None:
        environment["DEPOT_TS_HOST"] = ts_host
    if ts_owner_login is not None:
        environment["DEPOT_TS_OWNER_LOGIN"] = ts_owner_login
    return plistlib.dumps(
        {
            "Label": "com.depot.daemon",
            "ProgramArguments": [
                str(uv_path),
                "run",
                "--project",
                str(project_root),
                "python",
                "-m",
                "depot.daemon",
            ],
            "WorkingDirectory": str(project_root),
            "EnvironmentVariables": environment,
            "RunAtLoad": True,
            "KeepAlive": True,
            "StandardOutPath": str(state_dir / "daemon.log"),
            "StandardErrorPath": str(state_dir / "daemon.err.log"),
        },
        sort_keys=False,
    )


def install_launch_agent(
    *,
    project_root: Path,
    uv_path: Path,
    home: Path,
    path_value: str,
    uid: int,
    config_path: Path | None = None,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
    sleeper: Callable[[float], None] = time.sleep,
) -> InstallResult:
    if not project_root.is_dir():
        raise ValueError(f"Depot project root is not a directory: {project_root}")
    if not uv_path.is_file() or not os.access(uv_path, os.X_OK):
        raise ValueError(f"uv executable is unavailable: {uv_path}")
    launch_agents = home / "Library" / "LaunchAgents"
    state_dir = home / ".local" / "state" / "depot"
    launch_agents.mkdir(parents=True, exist_ok=True)
    state_dir.mkdir(parents=True, exist_ok=True)
    plist_path = launch_agent_path(home)
    installed = read_launch_agent_environment(home)
    ts_host = installed.get("DEPOT_TS_HOST")
    ts_owner_login = installed.get("DEPOT_TS_OWNER_LOGIN")
    rendered = render_launch_agent(
        project_root=project_root,
        uv_path=uv_path,
        home=home,
        path_value=path_value,
        config_path=config_path,
        ts_host=ts_host,
        ts_owner_login=ts_owner_login,
    )
    changed = not plist_path.exists() or plist_path.read_bytes() != rendered
    if changed:
        descriptor, temporary_name = tempfile.mkstemp(dir=launch_agents, prefix=".depot-plist-")
        temporary_path = Path(temporary_name)
        try:
            with os.fdopen(descriptor, "wb") as temporary:
                temporary.write(rendered)
                temporary.flush()
                os.fsync(temporary.fileno())
            os.replace(temporary_path, plist_path)
        finally:
            temporary_path.unlink(missing_ok=True)
    service = f"gui/{uid}/com.depot.daemon"
    present = runner(
        ["launchctl", "print", service],
        capture_output=True,
        text=True,
    )
    if present.returncode == 0 and changed:
        runner(["launchctl", "bootout", service], check=True)
        _bootstrap_launch_agent(
            domain=f"gui/{uid}",
            plist_path=plist_path,
            runner=runner,
            sleeper=sleeper,
        )
        action = "rebootstrapped"
    elif present.returncode == 0:
        runner(["launchctl", "kickstart", "-k", service], check=True)
        action = "kickstarted"
    else:
        _bootstrap_launch_agent(
            domain=f"gui/{uid}",
            plist_path=plist_path,
            runner=runner,
            sleeper=sleeper,
        )
        action = "bootstrapped"
    return InstallResult(plist_path=plist_path, action=action, changed=changed)
