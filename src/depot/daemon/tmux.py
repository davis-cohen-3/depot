"""All tmux invocations for the daemon go through this wrapper (subprocess, no libtmux)."""

from __future__ import annotations

import shlex
import subprocess
import time
from dataclasses import dataclass

# Shared dev-server session convention. Task 07's trash guard blocks on it; task 08 imports
# both symbols when it *creates* dev sessions — a rename here breaks 08 at import, by design.
DEV_TAG = "@depot_dev"
_SHELL_COMMANDS = {"bash", "dash", "fish", "nu", "sh", "zsh"}
_SUBMIT_SETTLE_SECONDS = 0.1


def dev_session_name(project: str, workspace: str) -> str:
    return f"dev-{project}--{workspace}"


def dev_session_live(socket: str, project: str, workspace: str) -> bool:
    # Fail-safe: a session occupying the reserved dev name (tagged DEV_TAG by task 08, or an
    # untagged collision we cannot disprove) blocks trash — never force-remove out from under it.
    return has_session(socket, dev_session_name(project, workspace))


def _run(socket: str, *args: str) -> subprocess.CompletedProcess[str]:
    # timeout: a wedged tmux must never hang the daemon indefinitely
    return subprocess.run(["tmux", "-L", socket, *args], capture_output=True, text=True, timeout=5)


@dataclass(frozen=True)
class PaneState:
    dead: bool
    exit_status: int | None
    command: str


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
    dead_str, status_str, command, start_command = result.stdout.rstrip("\n").split("\t", 3)
    dead = dead_str == "1"
    exit_status = int(status_str) if dead and status_str.strip() else None
    if not dead and command in _SHELL_COMMANDS and start_command:
        command = start_command
    return PaneState(dead=dead, exit_status=exit_status, command=command)


def send_keys(socket: str, session: str, text: str) -> None:
    # -l (literal) + `--` so the seeded prompt is typed verbatim and NEVER interpreted as
    # tmux key names (C-c, Enter, ...). A separate Enter submits it. Hotspot: this types into
    # a live, possibly bypass-permissions agent session.
    _run(socket, "send-keys", "-t", session, "-l", "--", text)
    time.sleep(_SUBMIT_SETTLE_SECONDS)
    _run(socket, "send-keys", "-t", session, "Enter")


def capture_pane(socket: str, session: str) -> str:
    # -p prints the rendered visible pane content (tmux strips escapes) — the current screen,
    # not the raw byte history. This is the reliable source for prompt-pattern detection.
    result = _run(socket, "capture-pane", "-p", "-t", session)
    return result.stdout if result.returncode == 0 else ""


def pipe_pane(socket: str, session: str, log_path: str) -> None:
    # -o: toggle so a repeat call is idempotent-ish, but we only start it once per session.
    # The shell command appends; the daemon owns the log file's lifecycle. tmux runs this arg
    # through `sh -c`, so quote the path — a state dir with a space or metachar must not inject.
    _run(socket, "pipe-pane", "-o", "-t", session, f"cat >> {shlex.quote(log_path)}")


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
    # the caller sets it only after its pty client has attached.
    _run(socket, "new-session", "-d", "-s", name, "-t", f"={target}")


def new_chat_session(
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
