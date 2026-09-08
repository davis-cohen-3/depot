from __future__ import annotations

import shlex
import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest

from depot.config import LaunchPreset
from depot.daemon import tmux
from depot.daemon.launch import launch_session
from depot.daemon.store import Session, Store

NOW = "2026-08-03T10:00:00+00:00"


@pytest.fixture
def socket() -> Iterator[str]:
    name = f"depot-test-{uuid.uuid4().hex[:8]}"
    tmux.ensure_server(name)
    yield name
    subprocess.run(["tmux", "-L", name, "kill-server"], capture_output=True)


def launch(
    store: Store,
    socket: str,
    worktree: Path,
    preset: LaunchPreset,
    *,
    project: str = "depot",
    name: str = "main",
    now: str = NOW,
) -> Session:
    result, error = launch_session(
        store,
        socket,
        project=project,
        worktree=name,
        worktree_path=str(worktree),
        depot_env="dev",
        launcher=preset,
        now=now,
    )
    assert error == ""
    assert result is not None
    return result


def test_opaque_preset_runs_verbatim_and_injects_only_operational_identity(
    socket: str, tmp_path: Path
) -> None:
    output = tmp_path / "session-id"
    command = f"printf '%s' \"$DEPOT_SESSION_ID\" > {shlex.quote(str(output))}; sleep 30"
    store = Store(tmp_path / "depot.db")
    preset = LaunchPreset("native", command, provider="native", kind="agent")

    session = launch(store, socket, tmp_path, preset)

    assert output.read_text() == session.id
    assert tmux.get_session_option(socket, session.tmux_session, tmux.SESSION_TAG) == session.id
    assert tmux.get_session_option(socket, session.tmux_session, tmux.KIND_TAG) == "agent"
    assert tmux.session_env_var(socket, session.tmux_session, "DEPOT_ENV") == "dev"
    assert tmux.session_env_var(socket, session.tmux_session, "DEPOT_PROJECT") == "depot"
    assert tmux.session_env_var(socket, session.tmux_session, "DEPOT_WORKTREE") == "main"
    assert tmux.session_env_var(socket, session.tmux_session, "DEPOT_SESSION_ID") == session.id
    assert tmux.session_env_var(socket, session.tmux_session, "DEPOT_ROOT_PATH") is None
    assert tmux.session_env_var(socket, session.tmux_session, "DEPOT_WORKSPACE_NAME") is None
    assert store.open_sessions() == [session]


def test_two_sessions_share_a_worktree_without_provider_or_prompt_state(
    socket: str, tmp_path: Path
) -> None:
    store = Store(tmp_path / "depot.db")
    first = launch(store, socket, tmp_path, LaunchPreset("agent", "sleep 30", "codex", "agent"))
    # A later timestamp keeps open_sessions() ordering deterministic: with a shared frozen NOW
    # the ORDER BY (created_at, id) tie broke on random UUID — a coin-flip gate.
    second = launch(
        store,
        socket,
        tmp_path,
        LaunchPreset("shell", "sleep 30", None, "terminal"),
        now="2026-08-03T10:00:05+00:00",
    )

    assert first.id != second.id
    assert first.tmux_session != second.tmux_session
    assert [(item.launcher, item.kind) for item in store.open_sessions()] == [
        ("agent", "agent"),
        ("shell", "terminal"),
    ]


def test_launch_rejects_a_missing_worktree_without_creating_state(
    socket: str, tmp_path: Path
) -> None:
    store = Store(tmp_path / "depot.db")
    result, error = launch_session(
        store,
        socket,
        project="depot",
        worktree="gone",
        worktree_path=str(tmp_path / "missing"),
        depot_env="dev",
        launcher=LaunchPreset("shell", "sleep 30", kind="terminal"),
        now=NOW,
    )

    assert result is None
    assert "not a directory" in error
    assert store.all_sessions() == []


def test_database_failure_kills_the_new_tmux_process(
    socket: str, tmp_path: Path, monkeypatch
) -> None:
    store = Store(tmp_path / "depot.db")
    monkeypatch.setattr(
        store, "add_session", lambda _session: (_ for _ in ()).throw(RuntimeError("db"))
    )

    result, error = launch_session(
        store,
        socket,
        project="depot",
        worktree="main",
        worktree_path=str(tmp_path),
        depot_env="dev",
        launcher=LaunchPreset("shell", "sleep 30", kind="terminal"),
        now=NOW,
    )

    assert result is None
    assert error == "db"
    assert tmux.list_sessions(socket) == []


def test_launcher_whose_command_dies_instantly_keeps_an_inspectable_dead_pane(
    socket: str, tmp_path: Path
) -> None:
    store = Store(tmp_path / "depot.db")
    preset = LaunchPreset("bogus", "definitely-not-a-command-xyz", kind="agent")

    session = launch(store, socket, tmp_path, preset)

    assert tmux.has_session(socket, session.tmux_session) is True
    for _ in range(100):
        state = tmux.pane_state(socket, session.tmux_session)
        if state is not None and state.dead:
            break
        subprocess.run(["sleep", "0.02"])
    pane = tmux.pane_state(socket, session.tmux_session)
    assert pane is not None and pane.dead
    assert store.open_sessions() == [session]


def test_a_session_that_vanishes_before_tagging_stores_no_row(
    socket: str, tmp_path: Path, monkeypatch
) -> None:
    store = Store(tmp_path / "depot.db")
    monkeypatch.setattr(tmux, "has_session", lambda _socket, _name: False)

    result, error = launch_session(
        store,
        socket,
        project="depot",
        worktree="main",
        worktree_path=str(tmp_path),
        depot_env="dev",
        launcher=LaunchPreset("bogus", "definitely-not-a-command-xyz", kind="agent"),
        now=NOW,
    )

    assert result is None
    assert error == "launcher 'bogus' exited before it could be tagged"
    assert store.all_sessions() == []
