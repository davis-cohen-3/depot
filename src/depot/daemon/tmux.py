"""All tmux invocations for the daemon go through this wrapper (subprocess, no libtmux)."""

from __future__ import annotations

import subprocess
from dataclasses import dataclass

from depot.config import SessionKind, coerce_kind

DEV_TAG = "@depot_dev"
SESSION_TAG = "@depot_session_id"
KIND_TAG = "@depot_kind"
_SHELL_COMMANDS = {"bash", "dash", "fish", "nu", "sh", "zsh"}


def dev_session_name(project: str, worktree: str) -> str:
    return f"dev-{project}--{worktree}"


def dev_session_live(socket: str, project: str, worktree: str) -> bool:
    # Fail-safe: a session occupying the reserved dev name (tagged DEV_TAG by task 08, or an
    # untagged collision we cannot disprove) blocks trash — never force-remove out from under it.
    return has_session(socket, dev_session_name(project, worktree))


def _run(socket: str, *args: str) -> subprocess.CompletedProcess[str]:
    # timeout: a wedged tmux must never hang the daemon indefinitely
    return subprocess.run(["tmux", "-L", socket, *args], capture_output=True, text=True, timeout=5)


@dataclass(frozen=True)
class PaneState:
    dead: bool
    exit_status: int | None
    command: str


@dataclass(frozen=True)
class SessionTags:
    session_id: str | None
    kind: SessionKind | None
    legacy_id: str | None
    dev: str | None = None


def _pane_fields(dead_str: str, status_str: str, command: str, start_command: str) -> PaneState:
    dead = dead_str == "1"
    exit_status = int(status_str) if dead and status_str.strip() else None
    if not dead and command in _SHELL_COMMANDS and start_command:
        command = start_command
    return PaneState(dead=dead, exit_status=exit_status, command=command)


def pane_states(socket: str) -> dict[str, PaneState]:
    """Every session's pane state from ONE tmux call, keyed by session name.

    `build_tree` used to spend a `display-message` round-trip per session and per dev app.
    Only the active pane of the current window is kept, so a row here means exactly what the
    single-session `pane_state` lookup would have returned.
    """
    result = _run(
        socket,
        "list-panes",
        "-a",
        "-F",
        "#{session_name}\t#{window_active}\t#{pane_active}\t#{pane_dead}\t"
        "#{pane_dead_status}\t#{pane_current_command}\t#{pane_start_command}",
    )
    if result.returncode != 0:
        return {}
    out: dict[str, PaneState] = {}
    for line in result.stdout.splitlines():
        values = line.split("\t", 6)
        if len(values) != 7 or values[1] != "1" or values[2] != "1":
            continue
        out[values[0]] = _pane_fields(values[3], values[4], values[5], values[6])
    return out


def pane_state(socket: str, session: str) -> PaneState | None:
    result = _run(
        socket,
        "display-message",
        "-p",
        "-t",
        session,
        "#{pane_dead}\t#{pane_dead_status}\t#{pane_current_command}\t#{pane_start_command}",
    )
    # A live server with no matching session returns rc=0 and empty output, not an error.
    if result.returncode != 0 or not result.stdout.strip():
        return None
    return _pane_fields(*result.stdout.rstrip("\n").split("\t", 3))


def server_alive(socket: str) -> bool:
    return _run(socket, "list-sessions").returncode == 0


def ensure_server(socket: str) -> None:
    # exit-empty off must ride the same client invocation: with the default (on),
    # a session-less server exits the moment start-server's client disconnects.
    # remain-on-exit is a server-wide default rather than a per-session option because a
    # command that dies within milliseconds destroys its session before any follow-up
    # set-option can land; inherited at pane creation, the dead pane stays inspectable.
    _run(
        socket,
        "start-server",
        ";",
        "set-option",
        "-s",
        "exit-empty",
        "off",
        ";",
        "set-option",
        "-g",
        "remain-on-exit",
        "on",
    )


def set_global_option(socket: str, option: str, value: str) -> None:
    _run(socket, "set-option", "-g", option, value)


def has_session(socket: str, name: str) -> bool:
    # "=" forces an exact match; bare -t does fnmatch/prefix matching.
    return _run(socket, "has-session", "-t", f"={name}").returncode == 0


def get_session_option(socket: str, session: str, option: str) -> str | None:
    # show-options/set-option/kill-session resolve bare -t EXACTLY in tmux 3.7
    # (no prefix matching, and the "=" prefix is rejected here, unlike has-session).
    result = _run(socket, "show-options", "-t", session, "-v", option)
    if result.returncode != 0:
        return None
    return result.stdout.rstrip("\n") or None


def session_env_var(socket: str, session: str, name: str) -> str | None:
    # Reads a var from the session environment (`new-session -e KEY=VAL`). tmux prints
    # "NAME=value" when set; an unknown var or missing session is a non-zero exit.
    result = _run(socket, "show-environment", "-t", session, name)
    if result.returncode != 0:
        return None
    line = result.stdout.rstrip("\n")
    prefix = f"{name}="
    return line[len(prefix) :] if line.startswith(prefix) else None


def new_viewer_session(socket: str, name: str, target: str) -> None:
    # Grouped to the target so it mirrors content. destroy-unattached must NOT be
    # set here: tmux reaps an unattached session the moment the option lands, so
    # the caller sets it only after its pty client has attached. status off rides
    # the same invocation: the pane is rendered in a browser, where a tmux status
    # bar is a stolen row that belongs to the agent's output.
    _run(
        socket,
        "new-session",
        "-d",
        "-s",
        name,
        "-t",
        f"={target}",
        ";",
        "set-option",
        "-t",
        name,
        "status",
        "off",
    )


def new_session(
    socket: str, name: str, cwd: str, command: str, env_vars: dict[str, str]
) -> tuple[bool, str]:
    args = ["new-session", "-d", "-s", name, "-c", cwd]
    for key, value in env_vars.items():
        args += ["-e", f"{key}={value}"]
    result = _run(socket, *args, command)
    return result.returncode == 0, result.stderr.strip()


def set_session_option(socket: str, session: str, option: str, value: str) -> None:
    _run(socket, "set-option", "-t", session, option, value)


def kill_session(socket: str, name: str) -> None:
    _run(socket, "kill-session", "-t", name)


def session_attached_count(socket: str, session: str) -> int:
    result = _run(socket, "display-message", "-p", "-t", session, "#{session_attached}")
    if result.returncode != 0:
        return 0
    try:
        return int(result.stdout.strip())
    except ValueError:
        return 0


def session_tags(socket: str) -> dict[str, SessionTags]:
    """Return Depot ownership tags for every tmux session on the socket.

    ``@depot_chat_id`` is intentionally read as a migration-only fallback. New sessions must
    carry ``@depot_session_id`` and ``@depot_kind``; untagged sessions remain invisible to Depot.
    """
    result = _run(
        socket,
        "list-sessions",
        "-F",
        f"#{{session_name}}\t#{{{SESSION_TAG}}}\t#{{{KIND_TAG}}}\t#{{@depot_chat_id}}"
        f"\t#{{{DEV_TAG}}}",
    )
    if result.returncode != 0:
        return {}
    out: dict[str, SessionTags] = {}
    for line in result.stdout.splitlines():
        # maxsplit keeps a tab inside the last field from discarding the whole line
        values = line.split("\t", 4)
        if len(values) != 5:
            continue
        name = values[0]
        out[name] = SessionTags(
            session_id=values[1] or None,
            kind=coerce_kind(values[2]),
            legacy_id=values[3] or None,
            dev=values[4] or None,
        )
    return out


def list_sessions(socket: str) -> list[str]:
    result = _run(socket, "list-sessions", "-F", "#{session_name}")
    if result.returncode != 0:
        return []
    return result.stdout.splitlines()
