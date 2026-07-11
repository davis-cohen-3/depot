"""Deterministic per-worktree dev-server ports (exported as DEPOT_PORT)."""

from __future__ import annotations

import hashlib
import socket
from typing import Collection

# Clear of the projects' pinned/default ports (3000/3001/3567) and common dev
# defaults, and below the OS ephemeral range (49152+) so seeds are rarely squatted.
PORT_BASE = 43000
PORT_SPAN = 1000


def seed_port(project_name: str, worktree_name: str) -> int:
    """Stable port for (project, worktree) — same answer across Depot restarts,
    so archive scripts can re-derive the port a past run used without Depot
    persisting any state."""
    digest = hashlib.sha256(f"{project_name}:{worktree_name}".encode()).digest()
    return PORT_BASE + int.from_bytes(digest[:4], "big") % PORT_SPAN


def _is_free(port: int) -> bool:
    # No SO_REUSEADDR: on macOS it lets a specific-address bind succeed over an
    # active wildcard listener, which would report busy ports as free.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        try:
            sock.bind(("", port))
        except OSError:
            return False
    return True


def allocate_port(project_name: str, worktree_name: str, taken: Collection[int] = ()) -> int:
    """The seeded port when available, else the next free port (wrapping) in range.

    `taken` excludes ports Depot has already handed out this session — a just-started
    server may not have bound its port yet, so a bare bind-probe can't see it.
    """
    seed = seed_port(project_name, worktree_name)
    for offset in range(PORT_SPAN):
        port = PORT_BASE + (seed - PORT_BASE + offset) % PORT_SPAN
        if port not in taken and _is_free(port):
            return port
    raise RuntimeError(
        f"no free port in {PORT_BASE}-{PORT_BASE + PORT_SPAN - 1} "
        f"for {project_name}/{worktree_name}"
    )
