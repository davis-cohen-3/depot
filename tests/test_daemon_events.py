from __future__ import annotations

import asyncio
import json
import logging
import uuid
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from depot.daemon.app import _pump_events, create_app
from depot.daemon.env import DaemonEnv

HEADERS = {"Host": "localhost:33769", "Origin": "http://localhost:33769"}


class _RaisingWS:
    """Minimal WebSocket stand-in whose send_text raises a chosen exception once."""

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    async def send_text(self, _text: str) -> None:
        raise self._exc


def test_pump_events_logs_unexpected_failure_and_returns(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A non-disconnect error must not silently wedge the subscriber: the pump returns
    # (does not hang or propagate) and the failure is logged so it is observable.
    queue: asyncio.Queue[str] = asyncio.Queue()
    queue.put_nowait("event")
    with caplog.at_level(logging.WARNING, logger="depot.daemon.app"):
        asyncio.run(_pump_events(queue, _RaisingWS(ValueError("boom"))))  # type: ignore[arg-type]
    assert any("pump_events failed" in r.message for r in caplog.records)


def test_pump_events_swallows_routine_disconnect_silently(
    caplog: pytest.LogCaptureFixture,
) -> None:
    # A client going away mid-send is routine and must stay quiet.
    queue: asyncio.Queue[str] = asyncio.Queue()
    queue.put_nowait("event")
    with caplog.at_level(logging.WARNING, logger="depot.daemon.app"):
        asyncio.run(_pump_events(queue, _RaisingWS(WebSocketDisconnect(1006))))  # type: ignore[arg-type]
    assert not any("pump_events failed" in r.message for r in caplog.records)


def make_client(tmp_path: Path) -> TestClient:
    env = DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=tmp_path,
        ts_host=None,
    )
    return TestClient(create_app(env), base_url=f"http://localhost:{env.port}")


def test_refresh_broadcasts_tree_changed_to_all_subscribers(tmp_path: Path) -> None:
    client = make_client(tmp_path)

    with client.websocket_connect("/ws/events", headers=HEADERS) as first:
        with client.websocket_connect("/ws/events", headers=HEADERS) as second:
            response = client.post("/api/refresh", headers=HEADERS)

            assert response.status_code == 200
            assert json.loads(first.receive_text()) == {"type": "tree_changed"}
            assert json.loads(second.receive_text()) == {"type": "tree_changed"}
