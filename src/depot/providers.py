from __future__ import annotations

import os
import shlex
import shutil
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from depot.config import Profile


@dataclass(frozen=True)
class ProviderAdapter:
    name: str
    command_names: tuple[str, ...]
    application_paths: tuple[Path, ...]
    launch_template: str


@dataclass(frozen=True)
class ProviderResolution:
    available: bool
    executable: Path | None = None
    launch: str | None = None
    source: str | None = None
    error: str | None = None


class ProviderRegistry:
    def __init__(
        self,
        adapters: Iterable[ProviderAdapter],
        *,
        which: Callable[[str], str | None],
    ) -> None:
        self.adapters = {adapter.name: adapter for adapter in adapters}
        self.which = which

    def resolve(self, profile: Profile) -> ProviderResolution:
        adapter = self.adapters.get(profile.provider or profile.name)
        command = shlex.split(profile.launch)[0]
        uses_adapter = command == "auto" or (
            adapter is not None and command in adapter.command_names
        )
        if not uses_adapter:
            found = str(Path(command).expanduser()) if "/" in command else self.which(command)
            executable = Path(found) if found else Path(command).expanduser()
            if found and _is_executable(executable):
                return ProviderResolution(
                    available=True,
                    executable=executable,
                    launch=profile.launch,
                    source="explicit",
                )
            return ProviderResolution(
                available=False,
                executable=executable,
                error=f"configured executable {command!r} is unavailable",
            )
        if adapter is None:
            return ProviderResolution(
                available=False,
                error=f"no provider adapter registered for {profile.provider or profile.name!r}",
            )
        for command in adapter.command_names:
            found = self.which(command)
            if found:
                return self._resolved(
                    adapter,
                    Path(found),
                    "path",
                    configured_launch=profile.launch,
                    configured_command=command,
                )
        for path in adapter.application_paths:
            if _is_executable(path):
                return self._resolved(
                    adapter,
                    path,
                    "application",
                    configured_launch=profile.launch,
                    configured_command=adapter.command_names[0],
                )
        return ProviderResolution(
            available=False,
            error=f"no executable found for provider {adapter.name!r}",
        )

    @staticmethod
    def _resolved(
        adapter: ProviderAdapter,
        executable: Path,
        source: str,
        *,
        configured_launch: str,
        configured_command: str,
    ) -> ProviderResolution:
        rendered_executable = shlex.quote(str(executable))
        if configured_launch == "auto":
            launch = adapter.launch_template.format(executable=rendered_executable)
        else:
            stripped = configured_launch.lstrip()
            launch = rendered_executable + stripped[len(configured_command) :]
        return ProviderResolution(
            available=True,
            executable=executable,
            launch=launch,
            source=source,
        )


def _is_executable(path: Path) -> bool:
    return path.is_file() and os.access(path, os.X_OK)


def default_provider_registry(
    *,
    applications_dir: Path = Path("/Applications"),
    which: Callable[[str], str | None] = shutil.which,
) -> ProviderRegistry:
    return ProviderRegistry(
        adapters=(
            ProviderAdapter(
                name="claude",
                command_names=("claude",),
                application_paths=(),
                launch_template="{executable} {prompt}",
            ),
            ProviderAdapter(
                name="codex",
                command_names=("codex",),
                application_paths=(
                    applications_dir / "ChatGPT.app" / "Contents" / "Resources" / "codex",
                ),
                launch_template="{executable}",
            ),
        ),
        which=which,
    )
