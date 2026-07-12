from __future__ import annotations

import json
import uuid
from pathlib import Path

from fastapi.testclient import TestClient

from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv

HEADERS = {"Host": "localhost:33769", "Origin": "http://localhost:33769"}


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
