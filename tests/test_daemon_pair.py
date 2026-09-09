from __future__ import annotations

import asyncio
import uuid
from pathlib import Path

import pytest
from uvicorn import Config

import depot.daemon.__main__ as main_module
import depot.daemon.app as app_module
from fastapi.testclient import TestClient

from depot.daemon.app import SharedState, build_pair, create_app
from depot.daemon.env import DaemonEnv


def _env(tmp_path: Path) -> DaemonEnv:
    return DaemonEnv(
        name="prod",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33768,
        state_dir=tmp_path,
        ts_host="depot.example.ts.net",
        ts_owner_login="davis@example.com",
    )


def test_paired_listeners_are_backed_by_one_shared_state(tmp_path: Path) -> None:
    env = _env(tmp_path)

    loopback, gateway = build_pair(env)

    assert loopback.state.shared is gateway.state.shared
    assert isinstance(loopback.state.shared, SharedState)


def test_shared_state_reuses_one_worktree_lock_per_key() -> None:
    state = SharedState.create()

    first = state.worktree_lock("depot", "feature")
    again = state.worktree_lock("depot", "feature")
    other = state.worktree_lock("depot", "other")

    assert first is again
    assert first is not other


def test_shared_state_reuses_one_dev_lock_per_project() -> None:
    state = SharedState.create()

    first = state.dev_lock("depot")
    again = state.dev_lock("depot")
    other = state.dev_lock("other")

    assert first is again
    assert first is not other


def test_apps_built_independently_keep_their_own_state(tmp_path: Path) -> None:
    env = _env(tmp_path)

    first = create_app(env)
    second = create_app(env)

    assert first.state.shared is not second.state.shared


def test_paired_run_serves_two_listeners_sharing_one_state(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _env(tmp_path)
    served: list[object] = []

    class _CapturingServer:
        def __init__(self, config: Config) -> None:
            served.append(config.app)

        async def serve(self) -> None:
            return None

    monkeypatch.setattr(main_module, "Server", _CapturingServer)

    asyncio.run(main_module._run_pair(env))

    assert len(served) == 2
    loopback, gateway = served
    assert loopback.state.shared is gateway.state.shared  # type: ignore[attr-defined]


def test_boot_work_runs_once_across_the_paired_listeners(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    env = _env(tmp_path)
    reconciled: list[str] = []
    monkeypatch.setattr(app_module, "reconcile", lambda *a: reconciled.append("reconcile"))
    monkeypatch.setattr(app_module.tmux, "ensure_server", lambda *a: None)
    monkeypatch.setattr(app_module.tmux, "set_global_option", lambda *a: None)

    loopback, gateway = build_pair(env)

    with TestClient(loopback), TestClient(gateway):
        pass

    assert reconciled == ["reconcile"]
