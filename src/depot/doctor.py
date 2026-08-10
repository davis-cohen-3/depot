"""Read-only installation and remote-gateway diagnostics."""

from __future__ import annotations

import json
import os
import shlex
import shutil
import subprocess
import urllib.request
from collections.abc import Callable
from contextlib import AbstractContextManager
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from depot.config import (
    LaunchPreset,
    Project,
    launcher_migration_warning,
    load_launchers,
    load_projects,
    registry_lint,
)


@dataclass(frozen=True)
class ToolDiagnostic:
    available: bool
    executable: str | None
    source: str | None
    error: str | None
    state: str | None = None
    dns_name: str | None = None
    serve_url: str | None = None
    funnel: bool | None = None


@dataclass(frozen=True)
class DaemonDiagnostic:
    reachable: bool
    url: str
    environment: str | None
    tmux_alive: bool | None
    error: str | None


@dataclass(frozen=True)
class DoctorReport:
    config_path: str
    config_exists: bool
    projects: tuple[Project, ...]
    launchers: tuple[LaunchPreset, ...]
    tailscale: ToolDiagnostic
    daemon: DaemonDiagnostic
    gateway: DaemonDiagnostic | None = None
    faults: tuple[str, ...] = ()
    warnings: tuple[str, ...] = ()


def inspect_tailscale(
    *,
    app_path: Path = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
    which: Callable[[str], str | None] = shutil.which,
    runner: Callable[..., subprocess.CompletedProcess[str]] = subprocess.run,
) -> ToolDiagnostic:
    path_command = which("tailscale")
    if path_command:
        executable = path_command
        source = "path"
    elif app_path.is_file() and os.access(app_path, os.X_OK):
        executable = str(app_path)
        source = "application"
    else:
        return ToolDiagnostic(
            available=False,
            executable=None,
            source=None,
            error="tailscale CLI not found on PATH or in the standalone macOS app",
        )
    command_env = dict(os.environ)
    if source == "application":
        command_env["TAILSCALE_BE_CLI"] = "1"
    status_result = runner(
        [executable, "status", "--json"],
        capture_output=True,
        text=True,
        timeout=5,
        env=command_env,
    )
    try:
        status = json.loads(status_result.stdout) if status_result.returncode == 0 else {}
    except json.JSONDecodeError:
        status = {}
    if not status:
        return ToolDiagnostic(
            available=True,
            executable=executable,
            source=source,
            error=status_result.stderr.strip() or "could not read tailscale status",
        )
    dns_name = ((status.get("Self") or {}).get("DNSName") or "").rstrip(".") or None
    serve_result = runner(
        [executable, "serve", "status", "--json"],
        capture_output=True,
        text=True,
        timeout=5,
        env=command_env,
    )
    try:
        serve = json.loads(serve_result.stdout) if serve_result.returncode == 0 else {}
    except json.JSONDecodeError:
        serve = {}
    allow_funnel = serve.get("AllowFunnel") or {}
    return ToolDiagnostic(
        available=True,
        executable=executable,
        source=source,
        error=None,
        state=status.get("BackendState"),
        dns_name=dns_name,
        serve_url=f"https://{dns_name}/" if dns_name and serve.get("Web") else None,
        funnel=any(allow_funnel.values()),
    )


def inspect_daemon(
    *,
    port: int,
    opener: Callable[..., AbstractContextManager[Any]] = urllib.request.urlopen,
) -> DaemonDiagnostic:
    url = f"http://127.0.0.1:{port}"
    try:
        with opener(f"{url}/api/health", timeout=2) as response:
            health = json.loads(response.read())
    except (OSError, ValueError) as error:
        return DaemonDiagnostic(False, url, None, None, str(error))
    return DaemonDiagnostic(
        reachable=health.get("status") == "ok",
        url=url,
        environment=health.get("env"),
        tmux_alive=health.get("tmux_alive"),
        error=None,
    )


def _launcher_warnings(
    launchers: tuple[LaunchPreset, ...], which: Callable[[str], str | None]
) -> list[str]:
    warnings: list[str] = []
    for launcher in launchers:
        if "{prompt}" in launcher.launch:
            warnings.append(
                f"launcher {launcher.name!r}: '{{prompt}}' is a retired placeholder — the "
                "control plane runs commands verbatim and never substitutes a prompt"
            )
        try:
            command = shlex.split(launcher.launch)[0]
        except (ValueError, IndexError):
            warnings.append(f"launcher {launcher.name!r}: launch command failed to parse")
            continue
        if command == "auto":
            warnings.append(
                f"launcher {launcher.name!r}: 'auto' is a retired sentinel — provider probing "
                "was removed; configure the real command"
            )
        elif "/" in command:
            resolved = Path(command).expanduser()
            if not (resolved.is_file() and os.access(resolved, os.X_OK)):
                warnings.append(
                    f"launcher {launcher.name!r}: {command!r} is not an executable file"
                )
        elif which(command) is None:
            warnings.append(f"launcher {launcher.name!r}: {command!r} not found on PATH")
    return warnings


def inspect_installation(
    config_path: Path,
    *,
    port: int = 33768,
    gateway_port: int | None = None,
    tailscale: ToolDiagnostic | None = None,
    daemon: DaemonDiagnostic | None = None,
    gateway: DaemonDiagnostic | None = None,
    which: Callable[[str], str | None] = shutil.which,
) -> DoctorReport:
    exists = config_path.is_file()
    projects = tuple(load_projects(config_path)) if exists else ()
    launchers = tuple(load_launchers(config_path).values()) if exists else ()
    tailscale = tailscale or inspect_tailscale()
    daemon = daemon or inspect_daemon(port=port)
    if gateway is None and gateway_port is not None:
        gateway = inspect_daemon(port=gateway_port)

    faults: list[str] = []
    warnings: list[str] = []
    if not exists:
        faults.append(f"no Depot config at {config_path}")
    elif not launchers:
        faults.append(
            launcher_migration_warning(config_path)
            or f"{config_path} defines no launchers; the launch picker is empty"
        )
    if not daemon.reachable:
        faults.append(f"daemon unreachable at {daemon.url}: {daemon.error or 'not ready'}")
    if gateway is not None and not gateway.reachable:
        faults.append(
            f"remote gateway unreachable at {gateway.url}: {gateway.error or 'not ready'}"
        )
    if tailscale.funnel:
        faults.append("Tailscale Funnel is enabled — Depot forbids Funnel (tailnet-only)")

    warnings.extend(registry_lint(config_path))
    warnings.extend(_launcher_warnings(launchers, which))
    if not tailscale.available:
        warnings.append(tailscale.error or "tailscale CLI unavailable")
    elif tailscale.state != "Running":
        warnings.append(f"Tailscale is {tailscale.state or 'not running'} — remote access is down")

    return DoctorReport(
        config_path=str(config_path),
        config_exists=exists,
        projects=projects,
        launchers=launchers,
        tailscale=tailscale,
        daemon=daemon,
        gateway=gateway,
        faults=tuple(faults),
        warnings=tuple(warnings),
    )
