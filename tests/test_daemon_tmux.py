from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.daemon import tmux


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


def test_server_alive_is_false_for_never_started_socket(socket: str) -> None:
    assert tmux.server_alive(socket) is False


def test_list_sessions_is_empty_when_no_server(socket: str) -> None:
    assert tmux.list_sessions(socket) == []


def test_ensure_server_leaves_live_server_with_zero_sessions(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.server_alive(socket) is True
    assert tmux.list_sessions(socket) == []


def test_ensure_server_is_idempotent_and_preserves_sessions(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-abc"], check=True)

    tmux.ensure_server(socket)

    assert tmux.list_sessions(socket) == ["chat-abc"]


def test_has_session_tracks_session_existence(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.has_session(socket, "chat-abc") is False

    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-abc"], check=True)

    assert tmux.has_session(socket, "chat-abc") is True


def test_has_session_requires_exact_match_not_prefix(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-abcdef"], check=True)

    assert tmux.has_session(socket, "chat-abc") is False


def test_list_sessions_returns_all_names(socket: str) -> None:
    tmux.ensure_server(socket)
    for name in ("chat-abc", "dev-depot--main"):
        subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", name], check=True)

    assert sorted(tmux.list_sessions(socket)) == ["chat-abc", "dev-depot--main"]


def test_session_chat_ids_maps_tagged_and_untagged(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-1a2b3c4d"], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", "chat-1a2b3c4d", "@depot_chat_id", "uuid-1"],
        check=True,
    )
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "plain"], check=True)

    assert tmux.session_chat_ids(socket) == {"chat-1a2b3c4d": "uuid-1", "plain": None}


def test_get_session_option_reads_tag_or_none(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "dev-x"], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", "dev-x", "@depot_dev", "depot--main"],
        check=True,
    )

    assert tmux.get_session_option(socket, "dev-x", "@depot_dev") == "depot--main"
    assert tmux.get_session_option(socket, "dev-x", "@depot_chat_id") is None
    assert tmux.get_session_option(socket, "no-such", "@depot_dev") is None


def test_new_viewer_session_groups_to_target_and_kills_cleanly(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-base"], check=True)

    tmux.new_viewer_session(socket, "view-abc", target="chat-base")

    assert tmux.has_session(socket, "view-abc") is True
    group = subprocess.run(
        ["tmux", "-L", socket, "display-message", "-p", "-t", "view-abc", "#{session_group}"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert group != ""

    tmux.kill_session(socket, "view-abc")

    assert tmux.has_session(socket, "view-abc") is False
    assert tmux.has_session(socket, "chat-base") is True


def test_set_session_option_is_readable_back(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-s"], check=True)

    tmux.set_session_option(socket, "chat-s", "@depot_chat_id", "uuid-42")

    assert tmux.get_session_option(socket, "chat-s", "@depot_chat_id") == "uuid-42"


def test_new_chat_session_sets_cwd_env_and_runs_command(socket: str, tmp_path) -> None:
    tmux.ensure_server(socket)

    ok, error = tmux.new_chat_session(
        socket,
        "chat-1a2b3c4d",
        cwd=str(tmp_path),
        command="sleep 30",
        env_vars={"DEPOT_ROOT_PATH": "/repo", "DEPOT_WORKSPACE_NAME": "main"},
    )

    assert (ok, error) == (True, "")
    pane_path = subprocess.run(
        [
            "tmux",
            "-L",
            socket,
            "display-message",
            "-p",
            "-t",
            "chat-1a2b3c4d",
            "#{pane_current_path}",
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert Path(pane_path).resolve() == tmp_path.resolve()
    shown = subprocess.run(
        ["tmux", "-L", socket, "show-environment", "-t", "chat-1a2b3c4d"],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    assert "DEPOT_ROOT_PATH=/repo" in shown
    assert "DEPOT_WORKSPACE_NAME=main" in shown


def test_new_chat_session_duplicate_name_reports_failure(socket: str, tmp_path) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-dup"], check=True)

    ok, error = tmux.new_chat_session(
        socket, "chat-dup", cwd=str(tmp_path), command="sleep 30", env_vars={}
    )

    assert ok is False
    assert "duplicate" in error


def test_pane_state_reports_alive_running_command(socket: str) -> None:
    tmux.ensure_server(socket)
    states = []
    for index in range(20):
        session = f"chat-{index}"
        subprocess.run(
            ["tmux", "-L", socket, "new-session", "-d", "-s", session, "sleep 30"], check=True
        )
        states.append(tmux.pane_state(socket, session))

    assert all(state.dead is False for state in states)
    assert all(state.exit_status is None for state in states)
    assert all("sleep" in state.command for state in states)


def test_pane_state_reports_dead_with_exit_status(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "set-option", "-g", "remain-on-exit", "on"], check=True)
    subprocess.run(
        ["tmux", "-L", socket, "new-session", "-d", "-s", "chat-b", "sh -c 'exit 3'"], check=True
    )
    for _ in range(100):
        if tmux.pane_state(socket, "chat-b").dead:
            break
        subprocess.run(["sleep", "0.02"])

    state = tmux.pane_state(socket, "chat-b")

    assert state.dead is True
    assert state.exit_status == 3


def test_pane_state_of_missing_session_is_none(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.pane_state(socket, "no-such") is None


def test_send_keys_literal_delivers_text_verbatim_then_enter(socket: str, tmp_path: Path) -> None:
    tmux.ensure_server(socket)
    out = tmp_path / "typed.txt"
    # a shell reads a line and writes it; hostile key-name-like text must land literally
    subprocess.run(
        [
            "tmux",
            "-L",
            socket,
            "new-session",
            "-d",
            "-s",
            "chat-k",
            f"sh -c 'read x; echo \"$x\" > {out}'",
        ],
        check=True,
    )
    hostile = "Enter C-c $(touch /tmp/x) ; literal"

    tmux.send_keys(socket, "chat-k", hostile)
    for _ in range(100):
        if out.exists():
            break
        subprocess.run(["sleep", "0.02"])

    assert out.read_text().strip() == hostile


def test_capture_pane_returns_rendered_content(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(
        [
            "tmux",
            "-L",
            socket,
            "new-session",
            "-d",
            "-s",
            "chat-cap",
            "sh -c 'echo RENDERED; sleep 30'",
        ],
        check=True,
    )
    for _ in range(100):
        if "RENDERED" in tmux.capture_pane(socket, "chat-cap"):
            break
        subprocess.run(["sleep", "0.02"])

    assert "RENDERED" in tmux.capture_pane(socket, "chat-cap")


def test_capture_pane_of_missing_session_is_empty(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.capture_pane(socket, "no-such") == ""


def test_pipe_pane_streams_output_to_log(socket: str, tmp_path: Path) -> None:
    tmux.ensure_server(socket)
    log = tmp_path / "s.log"
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-c"], check=True)

    tmux.pipe_pane(socket, "chat-c", str(log))
    subprocess.run(
        ["tmux", "-L", socket, "send-keys", "-t", "chat-c", "echo streamed-marker", "Enter"],
        check=True,
    )
    for _ in range(100):
        if log.exists() and "streamed-marker" in log.read_text(errors="replace"):
            break
        subprocess.run(["sleep", "0.02"])

    assert "streamed-marker" in log.read_text(errors="replace")


def test_pipe_pane_streams_to_log_path_with_spaces(socket: str, tmp_path: Path) -> None:
    # tmux runs the pipe-pane arg through `sh -c`; an unquoted path with a space would split
    # into `cat >> /a/b dir/s.log` and stream nothing. Proves the shlex.quote guard holds.
    tmux.ensure_server(socket)
    log_dir = tmp_path / "log dir"
    log_dir.mkdir()
    log = log_dir / "s.log"
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "chat-c"], check=True)

    tmux.pipe_pane(socket, "chat-c", str(log))
    subprocess.run(
        ["tmux", "-L", socket, "send-keys", "-t", "chat-c", "echo spaced-marker", "Enter"],
        check=True,
    )
    for _ in range(100):
        if log.exists() and "spaced-marker" in log.read_text(errors="replace"):
            break
        subprocess.run(["sleep", "0.02"])

    assert "spaced-marker" in log.read_text(errors="replace")


def test_dev_session_name_follows_the_canonical_convention() -> None:
    assert tmux.dev_session_name("depot", "feat-x") == "dev-depot--feat-x"


def test_dev_session_live_is_false_without_the_session(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.dev_session_live(socket, "depot", "main") is False


def test_dev_session_live_is_true_when_reserved_name_exists(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(
        ["tmux", "-L", socket, "new-session", "-d", "-s", tmux.dev_session_name("depot", "main")],
        check=True,
    )
    subprocess.run(
        ["tmux", "-L", socket, "set-option", "-t", "dev-depot--main", tmux.DEV_TAG, "depot--main"],
        check=True,
    )

    assert tmux.dev_session_live(socket, "depot", "main") is True


def test_session_env_var_reads_injected_value(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(
        [
            "tmux",
            "-L",
            socket,
            "new-session",
            "-d",
            "-s",
            "dev-p--w",
            "-e",
            "DEPOT_PORT=43123",
            "sleep 30",
        ],
        check=True,
    )

    assert tmux.session_env_var(socket, "dev-p--w", "DEPOT_PORT") == "43123"


def test_session_env_var_is_none_for_unset_var(socket: str) -> None:
    tmux.ensure_server(socket)
    subprocess.run(["tmux", "-L", socket, "new-session", "-d", "-s", "dev-p--w"], check=True)

    assert tmux.session_env_var(socket, "dev-p--w", "DEPOT_PORT") is None


def test_session_env_var_is_none_for_missing_session(socket: str) -> None:
    tmux.ensure_server(socket)

    assert tmux.session_env_var(socket, "no-such", "DEPOT_PORT") is None


def test_set_global_option_is_readable_back(socket: str) -> None:
    tmux.ensure_server(socket)

    tmux.set_global_option(socket, "aggressive-resize", "on")

    shown = subprocess.run(
        ["tmux", "-L", socket, "show-options", "-g", "aggressive-resize"],
        capture_output=True,
        text=True,
        check=True,
    )
    assert shown.stdout.strip() == "aggressive-resize on"
