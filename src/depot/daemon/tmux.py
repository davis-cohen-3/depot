"""All tmux invocations for the daemon go through this wrapper (subprocess, no libtmux)."""

from __future__ import annotations

import subprocess


def _run(socket: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["tmux", "-L", socket, *args], capture_output=True, text=True)


def server_alive(socket: str) -> bool:
    return _run(socket, "list-sessions").returncode == 0


def ensure_server(socket: str) -> None:
    # exit-empty off must ride the same client invocation: with the default (on),
    # a session-less server exits the moment start-server's client disconnects.
    _run(socket, "start-server", ";", "set-option", "-s", "exit-empty", "off")


def set_global_option(socket: str, option: str, value: str) -> None:
    _run(socket, "set-option", "-g", option, value)


def has_session(socket: str, name: str) -> bool:
    # "=" forces an exact match; bare -t does fnmatch/prefix matching.
    return _run(socket, "has-session", "-t", f"={name}").returncode == 0


def session_chat_ids(socket: str) -> dict[str, str | None]:
    """Every session on the socket -> its @depot_chat_id tag (None when untagged)."""
    result = _run(socket, "list-sessions", "-F", "#{session_name}\t#{@depot_chat_id}")
    if result.returncode != 0:
        return {}
    out: dict[str, str | None] = {}
    for line in result.stdout.splitlines():
        name, _, chat_id = line.partition("\t")
        out[name] = chat_id or None
    return out


def list_sessions(socket: str) -> list[str]:
    result = _run(socket, "list-sessions", "-F", "#{session_name}")
    if result.returncode != 0:
        return []
    return result.stdout.splitlines()
