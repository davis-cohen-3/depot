from __future__ import annotations

import pytest
import subprocess
from fastapi import FastAPI, WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from depot.daemon.app import create_gateway_app
from depot.daemon.env import DaemonEnv
from depot.daemon.middleware import TailscaleIdentityGuard


def _guarded_app() -> FastAPI:
    app = FastAPI()

    @app.get("/secret")
    def secret() -> dict[str, bool]:
        return {"ok": True}

    @app.websocket("/socket")
    async def socket(ws: WebSocket) -> None:
        await ws.accept()
        await ws.send_text("ok")
        await ws.close()

    app.add_middleware(TailscaleIdentityGuard, owner_login="davis@example.com")
    return app


def test_gateway_rejects_missing_malformed_duplicate_and_wrong_identity() -> None:
    with TestClient(_guarded_app()) as client:
        assert client.get("/secret").status_code == 403
        assert (
            client.get(
                "/secret", headers={"Tailscale-User-Login": " other@example.com"}
            ).status_code
            == 403
        )
        assert (
            client.get(
                "/secret",
                headers=[
                    ("Tailscale-User-Login", "davis@example.com"),
                    ("Tailscale-User-Login", "davis@example.com"),
                ],
            ).status_code
            == 403
        )
        assert (
            client.get("/secret", headers={"Tailscale-User-Login": "other@example.com"}).status_code
            == 403
        )
        assert client.get(
            "/secret", headers={"Tailscale-User-Login": "davis@example.com"}
        ).json() == {"ok": True}


def test_gateway_rejects_websocket_without_owner_identity() -> None:
    with TestClient(_guarded_app()) as client:
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/socket"):
                pass


def test_gateway_requires_owner_configuration(tmp_path) -> None:
    env = DaemonEnv(
        name="dev",
        socket="depot-gateway-test",
        port=33769,
        state_dir=tmp_path / "state",
    )

    with pytest.raises(ValueError, match="DEPOT_TS_OWNER_LOGIN"):
        create_gateway_app(env, projects_path=tmp_path / "projects.yaml")


def test_gateway_authenticates_before_operational_routes(tmp_path) -> None:
    registry = tmp_path / "projects.yaml"
    registry.write_text("projects: {}\nlaunchers: {}\n")
    env = DaemonEnv(
        name="dev",
        socket="depot-gateway-route-test",
        port=33769,
        state_dir=tmp_path / "state",
        config_path=registry,
        ts_host="mac.tail1234.ts.net",
        ts_owner_login="davis@example.com",
    )
    try:
        with TestClient(
            create_gateway_app(env, projects_path=registry),
            base_url="https://mac.tail1234.ts.net",
        ) as client:
            assert client.get("/api/health").status_code == 403
            response = client.get(
                "/api/health",
                headers={"Tailscale-User-Login": "davis@example.com"},
            )
            assert response.status_code == 200
            assert response.json()["status"] == "ok"
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True, check=False)
