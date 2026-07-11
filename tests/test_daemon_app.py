from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import pytest
from fastapi import WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from depot.daemon import tmux
from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv


def make_env(ts_host: str | None = None) -> DaemonEnv:
    return DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=Path("/tmp/depot-test-state"),
        ts_host=ts_host,
    )


def make_client(env: DaemonEnv) -> TestClient:
    return TestClient(create_app(env), base_url=f"http://localhost:{env.port}")


def test_health_reports_env_and_dead_tmux() -> None:
    env = make_env()
    client = make_client(env)

    response = client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {
        "status": "ok",
        "env": "dev",
        "socket": env.socket,
        "port": 33769,
        "tmux_alive": False,
    }


def test_foreign_origin_is_rejected() -> None:
    client = make_client(make_env())

    response = client.get("/api/health", headers={"Origin": "https://evil.example"})

    assert response.status_code == 403


def test_allowed_localhost_origin_passes() -> None:
    client = make_client(make_env())

    response = client.get("/api/health", headers={"Origin": "http://localhost:33769"})

    assert response.status_code == 200


def test_foreign_host_is_rejected() -> None:
    client = make_client(make_env())

    response = client.get("/api/health", headers={"Host": "attacker.example:33769"})

    assert response.status_code == 403


def test_missing_origin_on_post_is_rejected() -> None:
    env = make_env()
    app = create_app(env)

    @app.post("/api/echo")
    def echo() -> dict[str, bool]:
        return {"ok": True}

    client = TestClient(app, base_url=f"http://localhost:{env.port}")

    assert client.post("/api/echo").status_code == 403
    assert (
        client.post("/api/echo", headers={"Origin": f"http://localhost:{env.port}"}).status_code
        == 200
    )


def test_duplicate_origin_headers_are_rejected() -> None:
    client = make_client(make_env())

    response = client.get(
        "/api/health",
        headers=[
            ("Origin", "https://evil.example"),
            ("Origin", "http://localhost:33769"),
        ],
    )

    assert response.status_code == 403


def test_configured_ts_host_origin_and_host_pass() -> None:
    env = make_env(ts_host="mac.tail1234.ts.net")
    client = TestClient(create_app(env), base_url="https://mac.tail1234.ts.net")

    response = client.get("/api/health", headers={"Origin": "https://mac.tail1234.ts.net"})

    assert response.status_code == 200


def test_websocket_handshake_with_foreign_origin_is_rejected() -> None:
    env = make_env()
    app = create_app(env)

    @app.websocket("/ws/echo")
    async def echo(ws: WebSocket) -> None:
        await ws.accept()
        await ws.send_text("hi")

    client = TestClient(app, base_url=f"http://localhost:{env.port}")

    # websocket_connect ignores base_url for the Host header, so set it explicitly
    host = {"Host": f"localhost:{env.port}"}

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect(
            "/ws/echo", headers={"Origin": "https://evil.example", **host}
        ) as ws:
            ws.receive_text()

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/echo", headers=host) as ws:
            ws.receive_text()

    with client.websocket_connect(
        "/ws/echo", headers={"Origin": f"http://localhost:{env.port}", **host}
    ) as ws:
        assert ws.receive_text() == "hi"


def test_lifespan_boots_tmux_server_with_options() -> None:
    env = make_env()
    try:
        with make_client(env):
            assert tmux.server_alive(env.socket) is True
            shown = subprocess.run(
                ["tmux", "-L", env.socket, "show-options", "-gw"],
                capture_output=True,
                text=True,
                check=True,
            ).stdout
        assert "window-size latest" in shown
        assert "aggressive-resize on" in shown
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)
