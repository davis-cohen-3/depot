import asyncio
from pathlib import Path

import pytest

from depot.config import Project
from depot.ports import PORT_BASE, PORT_SPAN, seed_port
from depot.servers import ServerHandle, ServerManager
from depot.worktrees import Worktree


def _project(path: Path, dev_cmd: str | None) -> Project:
    return Project(name="proj", repo=path, worktree_root=path, dev_cmd=dev_cmd)


def _worktree(path: Path, name: str = "wt") -> Worktree:
    return Worktree(
        project="proj", name=name, path=path, branch="b", dirty=False, ahead=0, behind=0
    )


async def _drain(manager: ServerManager, handle: ServerHandle) -> None:
    """Wait until _pump_output finishes (it pops the handle on process exit)."""
    for _ in range(500):
        if manager.handle_for(handle.project, handle.worktree) is None:
            return
        await asyncio.sleep(0.01)
    raise AssertionError("server did not exit in time")


def test_start_exports_depot_port(tmp_path: Path) -> None:
    async def run() -> None:
        manager = ServerManager()
        handle = await manager.start(
            _project(tmp_path, 'echo "PORT=$DEPOT_PORT"'), _worktree(tmp_path)
        )
        assert PORT_BASE <= handle.port < PORT_BASE + PORT_SPAN
        await _drain(manager, handle)
        assert f"PORT={handle.port}" in handle.log

    asyncio.run(run())


def test_start_skips_ports_of_running_servers(tmp_path: Path) -> None:
    async def run() -> None:
        manager = ServerManager()
        seed = seed_port("proj", "wt")
        # Simulate a live server already holding this worktree's seeded port.
        manager._handles[("proj", "other")] = ServerHandle(
            project="proj", worktree="other", process=None, started_at=0.0, port=seed
        )
        handle = await manager.start(_project(tmp_path, "true"), _worktree(tmp_path))
        assert handle.port != seed
        await _drain(manager, handle)

    asyncio.run(run())


def test_start_without_dev_cmd_raises(tmp_path: Path) -> None:
    async def run() -> None:
        with pytest.raises(ValueError):
            await ServerManager().start(_project(tmp_path, None), _worktree(tmp_path))

    asyncio.run(run())
