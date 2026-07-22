"""Session guard: tests must not leak live tmux servers.

Every tmux-using test creates a throwaway `depot-test-*` socket and must kill it in
teardown (agent_docs/testing.md). ensure_server() sets `exit-empty off`, so a leaked
server never exits on its own — this fixture fails the run and names the sockets.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Iterator

import pytest


def _socket_dir() -> Path:
    return Path(os.environ.get("TMUX_TMPDIR", "/tmp")) / f"tmux-{os.getuid()}"


def _live_test_servers() -> set[str]:
    live: set[str] = set()
    for sock in _socket_dir().glob("depot-test-*"):
        try:
            probe = subprocess.run(
                ["tmux", "-S", str(sock), "list-sessions"], capture_output=True, timeout=5
            )
        except subprocess.TimeoutExpired:
            live.add(sock.name)
            continue
        if probe.returncode == 0:
            live.add(sock.name)
    return live


@pytest.fixture(scope="session", autouse=True)
def no_leaked_tmux_test_servers() -> Iterator[None]:
    before = _live_test_servers()
    yield
    leaked = _live_test_servers() - before
    assert not leaked, (
        "tests leaked live tmux servers (kill-server missing from teardown): "
        + ", ".join(sorted(leaked))
    )
