from __future__ import annotations

import json
import subprocess
import time
import uuid
from pathlib import Path
from typing import Iterator

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from depot.daemon import tmux
from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv


@pytest.fixture
def env(tmp_path: Path) -> Iterator[DaemonEnv]:
    e = DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=tmp_path,
        ts_host=None,
    )
    tmux.ensure_server(e.socket)
    yield e
    subprocess.run(["tmux", "-L", e.socket, "kill-server"], capture_output=True)


HEADERS = {"Host": "localhost:33769", "Origin": "http://localhost:33769"}


def make_client(env: DaemonEnv) -> TestClient:
    return TestClient(create_app(env), base_url=f"http://localhost:{env.port}")


def tagged_cat_session(env: DaemonEnv, name: str = "chat-e2e") -> str:
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", name, "cat"], check=True)
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", name, "@depot_chat_id", "uuid-e2e"],
        check=True,
    )
    return name


def recv_until(ws, needle: bytes, limit_seconds: float = 8.0) -> bytes:
    got = b""
    deadline = time.monotonic() + limit_seconds
    while needle not in got:
        assert time.monotonic() < deadline, f"never saw {needle!r} in {got!r}"
        msg = ws.receive()
        got += msg.get("bytes") or b""
    return got


def test_ws_to_nonexistent_session_is_refused(env: DaemonEnv) -> None:
    client = make_client(env)

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/term/chat-nope", headers=HEADERS) as ws:
            ws.receive_bytes()


def test_ws_to_untagged_session_is_refused(env: DaemonEnv) -> None:
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", "not-ours"], check=True)
    client = make_client(env)

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/term/not-ours", headers=HEADERS) as ws:
            ws.receive_bytes()


def test_keystrokes_round_trip_through_tagged_session(env: DaemonEnv) -> None:
    target = tagged_cat_session(env)
    client = make_client(env)

    with client.websocket_connect(f"/ws/term/{target}", headers=HEADERS) as ws:
        ws.send_bytes(b"marco\r")
        recv_until(ws, b"marco")


def test_resize_frame_resizes_the_tmux_client(env: DaemonEnv) -> None:
    target = tagged_cat_session(env)
    client = make_client(env)

    with client.websocket_connect(f"/ws/term/{target}", headers=HEADERS) as ws:
        ws.send_text(json.dumps({"type": "resize", "cols": 95, "rows": 33}))
        deadline = time.monotonic() + 8
        sizes: list[str] = []
        while time.monotonic() < deadline:
            out = subprocess.run(
                [
                    "tmux",
                    "-L",
                    env.socket,
                    "list-clients",
                    "-F",
                    "#{client_width}x#{client_height}",
                ],
                capture_output=True,
                text=True,
            ).stdout
            sizes = out.split()
            if "95x33" in sizes:
                break
            time.sleep(0.2)
        assert "95x33" in sizes


def test_viewer_is_reaped_on_disconnect_and_base_survives(env: DaemonEnv) -> None:
    target = tagged_cat_session(env)
    client = make_client(env)

    with client.websocket_connect(f"/ws/term/{target}", headers=HEADERS) as ws:
        ws.send_bytes(b"x")
        deadline = time.monotonic() + 8
        while not any(s.startswith("view-") for s in tmux.list_sessions(env.socket)):
            assert time.monotonic() < deadline
            time.sleep(0.1)

    deadline = time.monotonic() + 8
    while any(s.startswith("view-") for s in tmux.list_sessions(env.socket)):
        assert time.monotonic() < deadline
        time.sleep(0.1)
    assert tmux.has_session(env.socket, target) is True


def test_malformed_control_frames_do_not_kill_the_connection(env: DaemonEnv) -> None:
    target = tagged_cat_session(env)
    client = make_client(env)

    with client.websocket_connect(f"/ws/term/{target}", headers=HEADERS) as ws:
        for junk in [
            "5",
            "null",
            "[]",
            '"resize"',
            "{not json",
            '{"type":"resize","cols":-1,"rows":9}',
        ]:
            ws.send_text(junk)
        ws.send_bytes(b"still-alive\r")
        recv_until(ws, b"still-alive")


def test_depot_dev_tagged_session_is_viewable(env: DaemonEnv) -> None:
    subprocess.run(
        ["tmux", "-L", env.socket, "new-session", "-d", "-s", "dev-p--w", "cat"], check=True
    )
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", "dev-p--w", "@depot_dev", "p--w"],
        check=True,
    )
    client = make_client(env)

    with client.websocket_connect("/ws/term/dev-p--w", headers=HEADERS) as ws:
        ws.send_bytes(b"devcheck\r")
        recv_until(ws, b"devcheck")


def test_viewer_sessions_are_never_viewable(env: DaemonEnv) -> None:
    tagged_cat_session(env)
    tmux.new_viewer_session(env.socket, "view-manual", target="chat-e2e")
    client = make_client(env)

    with pytest.raises(WebSocketDisconnect):
        with client.websocket_connect("/ws/term/view-manual", headers=HEADERS) as ws:
            ws.receive_bytes()


def test_harness_page_served_only_in_dev(env: DaemonEnv, tmp_path: Path) -> None:
    dev_client = make_client(env)
    assert dev_client.get("/dev/term.html").status_code == 200
    assert "xterm" in dev_client.get("/dev/term.html").text

    prod_env = DaemonEnv(
        name="prod", socket=env.socket, port=33769, state_dir=tmp_path, ts_host=None
    )
    prod_client = make_client(prod_env)
    assert prod_client.get("/dev/term.html").status_code == 404


def test_two_viewers_are_independent(env: DaemonEnv) -> None:
    target = tagged_cat_session(env)
    client = make_client(env)

    with client.websocket_connect(f"/ws/term/{target}", headers=HEADERS) as first:
        first.send_bytes(b"polo\r")
        recv_until(first, b"polo")
        with client.websocket_connect(f"/ws/term/{target}", headers=HEADERS) as second:
            recv_until(second, b"polo")

        # first still works after second closed
        first.send_bytes(b"again\r")
        recv_until(first, b"again")
    assert tmux.has_session(env.socket, target) is True
