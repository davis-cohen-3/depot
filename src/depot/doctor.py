from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from depot import worktrees
from depot.config import Profile, Project, load_profiles, load_projects
from depot.daemon.store import Store
from depot.providers import ProviderRegistry
from depot.workspace.identity import WorkspaceIdentityResolver


@dataclass(frozen=True)
class ProviderDiagnostic:
    name: str
    provider: str | None
    available: bool
    executable: str | None
    source: str | None
    error: str | None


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
class WorkspaceIdentityDiagnostic:
    project: str
    name: str
    path: str
    status: str
    memory_id: str | None
    registry_id: str | None
    ready: bool
    error: str | None


@dataclass(frozen=True)
class DoctorReport:
    config_path: str
    config_exists: bool
    providers: tuple[ProviderDiagnostic, ...]
    tailscale: ToolDiagnostic
    daemon: DaemonDiagnostic
    workspaces: tuple[WorkspaceIdentityDiagnostic, ...]


def inspect_providers(
    profiles: Mapping[str, Profile],
    registry: ProviderRegistry,
) -> tuple[ProviderDiagnostic, ...]:
    diagnostics = []
    for name in sorted(profiles):
        profile = profiles[name]
        resolution = registry.resolve(profile)
        diagnostics.append(
            ProviderDiagnostic(
                name=name,
                provider=profile.provider,
                available=resolution.available,
                executable=str(resolution.executable) if resolution.executable else None,
                source=resolution.source,
                error=resolution.error,
            )
        )
    return tuple(diagnostics)


def inspect_workspace_identities(
    projects: tuple[Project, ...] | list[Project],
    registry: Store,
) -> tuple[WorkspaceIdentityDiagnostic, ...]:
    resolver = WorkspaceIdentityResolver(registry)
    diagnostics = []
    for project in projects:
        for worktree in worktrees.discover(project):
            identity = resolver.inspect(
                root=worktree.path,
                project=project.name,
                name=worktree.name,
            )
            diagnostics.append(
                WorkspaceIdentityDiagnostic(
                    project=project.name,
                    name=worktree.name,
                    path=str(worktree.path),
                    status=identity.status,
                    memory_id=identity.memory_id,
                    registry_id=identity.registry_id,
                    ready=identity.ready,
                    error=identity.error,
                )
            )
    return tuple(diagnostics)


def inspect_tailscale(
    *,
    app_path: Path = Path("/Applications/Tailscale.app/Contents/MacOS/Tailscale"),
    which=shutil.which,
    runner=subprocess.run,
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
        detail = status_result.stderr.strip() or "could not read tailscale status"
        return ToolDiagnostic(
            available=True,
            executable=executable,
            source=source,
            error=detail,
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
    opener=urllib.request.urlopen,
) -> DaemonDiagnostic:
    url = f"http://127.0.0.1:{port}"
    try:
        with opener(f"{url}/api/health", timeout=2) as response:
            health = json.loads(response.read())
    except (OSError, ValueError) as error:
        return DaemonDiagnostic(
            reachable=False,
            url=url,
            environment=None,
            tmux_alive=None,
            error=str(error),
        )
    return DaemonDiagnostic(
        reachable=health.get("status") == "ok",
        url=url,
        environment=health.get("env"),
        tmux_alive=health.get("tmux_alive"),
        error=None,
    )


def inspect_installation(
    config_path: Path,
    registry: ProviderRegistry,
    *,
    state_dir: Path | None = None,
    port: int = 33768,
    tailscale: ToolDiagnostic | None = None,
    daemon: DaemonDiagnostic | None = None,
) -> DoctorReport:
    exists = config_path.is_file()
    profiles = load_profiles(config_path) if exists else {}
    projects = load_projects(config_path) if exists else []
    db_path = (state_dir or Path.home() / ".local" / "state" / "depot") / "depot.db"
    if db_path.is_file():
        workspaces = inspect_workspace_identities(projects, Store(db_path))
    else:
        with tempfile.TemporaryDirectory() as temporary:
            workspaces = inspect_workspace_identities(
                projects,
                Store(Path(temporary) / "depot.db"),
            )
    return DoctorReport(
        config_path=str(config_path),
        config_exists=exists,
        providers=inspect_providers(profiles, registry),
        tailscale=tailscale or inspect_tailscale(),
        daemon=daemon or inspect_daemon(port=port),
        workspaces=workspaces,
    )
