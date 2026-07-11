"""Dev server lifecycle: start/stop/log-tail as background asyncio subprocesses."""

from __future__ import annotations

import asyncio
import os
import signal
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Callable

from depot.config import Project
from depot.ports import allocate_port
from depot.worktrees import Worktree


@dataclass
class ServerHandle:
    project: str
    worktree: str
    process: asyncio.subprocess.Process
    started_at: float
    port: int = 0
    log: deque[str] = field(default_factory=lambda: deque(maxlen=2000))


class ServerManager:
    """Tracks running dev servers. Enforces `single_instance` at the project level."""

    def __init__(self) -> None:
        self._handles: dict[tuple[str, str], ServerHandle] = {}

    def running_in_project(self, project_name: str) -> list[ServerHandle]:
        return [h for (p, _), h in self._handles.items() if p == project_name]

    def handle_for(self, project_name: str, worktree_name: str) -> ServerHandle | None:
        return self._handles.get((project_name, worktree_name))

    async def start(
        self,
        project: Project,
        worktree: Worktree,
        on_output: Callable[[], None] | None = None,
    ) -> ServerHandle:
        if not project.dev_cmd:
            raise ValueError(f"{project.name} has no dev_cmd configured")

        port = allocate_port(
            project.name,
            worktree.name,
            taken={h.port for h in self._handles.values()},
        )
        process = await asyncio.create_subprocess_shell(
            project.dev_cmd,
            cwd=worktree.path,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.STDOUT,
            env={
                **os.environ,
                "DEPOT_ROOT_PATH": str(project.repo),
                "DEPOT_WORKSPACE_NAME": worktree.name,
                "DEPOT_PORT": str(port),
            },
        )
        handle = ServerHandle(
            project=project.name,
            worktree=worktree.name,
            process=process,
            started_at=time.time(),
            port=port,
        )
        self._handles[(project.name, worktree.name)] = handle
        asyncio.create_task(self._pump_output(handle, on_output))
        return handle

    async def _pump_output(
        self, handle: ServerHandle, on_output: Callable[[], None] | None
    ) -> None:
        assert handle.process.stdout is not None
        async for raw_line in handle.process.stdout:
            handle.log.append(raw_line.decode(errors="replace").rstrip())
            if on_output:
                on_output()
        await handle.process.wait()
        self._handles.pop((handle.project, handle.worktree), None)

    async def stop(self, handle: ServerHandle) -> None:
        if handle.process.returncode is not None:
            return
        try:
            handle.process.send_signal(signal.SIGTERM)
            await asyncio.wait_for(handle.process.wait(), timeout=5)
        except (ProcessLookupError, asyncio.TimeoutError):
            try:
                handle.process.kill()
            except ProcessLookupError:
                pass
        self._handles.pop((handle.project, handle.worktree), None)

    async def stop_all_in_project(self, project_name: str) -> None:
        for handle in self.running_in_project(project_name):
            await self.stop(handle)
