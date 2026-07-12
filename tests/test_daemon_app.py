from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import pytest
from fastapi import WebSocket
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import yaml

from depot.daemon import tmux
from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv
from depot.daemon.store import Chat, Store


def make_env(ts_host: str | None = None, state_dir: Path | None = None) -> DaemonEnv:
    return DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=state_dir or Path("/tmp/depot-test-state"),
        ts_host=ts_host,
    )


def init_worktree(root: Path, name: str) -> Path:
    path = root / name
    path.mkdir(parents=True)
    subprocess.run(["git", "init", "-q", "-b", "main", str(path)], check=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(path),
            "-c",
            "user.email=t@t",
            "-c",
            "user.name=t",
            "commit",
            "--allow-empty",
            "-q",
            "-m",
            "init",
        ],
        check=True,
    )
    return path


def write_registry(tmp_path: Path, worktree_root: Path) -> Path:
    registry = tmp_path / "projects.yaml"
    registry.write_text(
        yaml.safe_dump(
            {
                "projects": {
                    "testproj": {
                        "repo": str(tmp_path / "repo"),
                        "worktree_root": str(worktree_root),
                    }
                },
                "profiles": {
                    "claude": {"launch": "sleep 30", "seed_via": "arg"},
                    "codex": {"launch": "sleep 30", "seed_via": "send_keys"},
                },
            }
        )
    )
    return registry


def tree_chat(chat_id: str, workspace: str, session: str) -> Chat:
    return Chat(
        id=chat_id,
        project="testproj",
        workspace=workspace,
        profile="claude",
        tmux_session=session,
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=None,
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
    # no static mount — this test appends its own route after create_app
    app = create_app(env, web_dist=Path("/nonexistent"))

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
    # no static mount — this test appends its own route after create_app
    app = create_app(env, web_dist=Path("/nonexistent"))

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


def test_tree_joins_registry_worktrees_and_live_chats(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-live", "main", "chat-live"))
    store.add_chat(tree_chat("uuid-dead", "main", "chat-dead"))
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", "chat-live"], check=True)
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", "chat-live", "@depot_chat_id", "uuid-live"],
        check=True,
    )
    try:
        client = TestClient(
            create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
        )

        tree = client.get("/api/tree").json()

        (project,) = tree["projects"]
        assert project["name"] == "testproj"
        (workspace,) = project["workspaces"]
        assert workspace["name"] == "main"
        assert workspace["branch"] == "main"
        assert workspace["missing"] is False
        chats = {c["id"]: c for c in workspace["chats"]}
        assert chats["uuid-live"]["live"] is True
        assert chats["uuid-dead"]["live"] is False
        assert chats["uuid-live"]["state"] == "unknown"
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_tree_surfaces_recorded_transition_state(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-ni", "main", "chat-ni"))
    store.record_transition("uuid-ni", "running", "2026-07-12T10:00:00+00:00")
    store.record_transition("uuid-ni", "needs-input", "2026-07-12T10:00:09+00:00")
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    (chat,) = tree["projects"][0]["workspaces"][0]["chats"]
    assert chat["id"] == "uuid-ni"
    assert chat["state"] == "needs-input"


def test_tree_puts_orphan_chats_in_missing_workspace(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    Store(tmp_path / "depot.db").add_chat(tree_chat("uuid-orphan", "gone", "chat-orphan"))
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    (workspace,) = tree["projects"][0]["workspaces"]
    assert workspace["name"] == "gone"
    assert workspace["missing"] is True
    assert workspace["chats"][0]["id"] == "uuid-orphan"
    assert workspace["path"] is None
    assert workspace["branch"] is None


def test_tree_surfaces_adopted_chats_without_project(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    root = tmp_path / "workspaces"
    root.mkdir()
    registry = write_registry(tmp_path, root)
    adopted = Chat(
        id="uuid-adopted",
        project="",
        workspace="",
        profile="",
        tmux_session="chat-handmade",
        created_at="2026-07-11T10:00:00+00:00",
        closed_at=None,
    )
    Store(tmp_path / "depot.db").add_chat(adopted)
    client = TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )

    tree = client.get("/api/tree").json()

    assert tree["unassigned"][0]["id"] == "uuid-adopted"


def launch_client(tmp_path: Path, env: DaemonEnv) -> TestClient:
    root = tmp_path / "workspaces"
    init_worktree(root, "main")
    registry = write_registry(tmp_path, root)
    return TestClient(
        create_app(env, projects_path=registry), base_url=f"http://localhost:{env.port}"
    )


def post_json(client: TestClient, url: str, body: dict | None = None):
    origin = {"Origin": f"http://localhost:{client.base_url.port}"}
    return client.post(url, json=body, headers=origin)


def test_tree_includes_profile_names(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    tree = client.get("/api/tree").json()

    assert tree["profiles"] == ["claude", "codex"]


@pytest.mark.parametrize(
    "body, missing",
    [
        ({"project": "nope", "workspace": "main", "profile": "claude"}, "project"),
        ({"project": "testproj", "workspace": "nope", "profile": "claude"}, "workspace"),
        ({"project": "testproj", "workspace": "main", "profile": "nope"}, "profile"),
    ],
)
def test_launch_unknown_target_is_404(tmp_path: Path, body: dict, missing: str) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    response = post_json(client, "/api/chats", body)

    assert response.status_code == 404
    assert missing in response.json()["detail"]


def test_launch_creates_live_chat_visible_in_tree(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)
    try:
        response = post_json(
            client,
            "/api/chats",
            {"project": "testproj", "workspace": "main", "profile": "claude", "prompt": ""},
        )

        assert response.status_code == 201
        chat = response.json()
        assert chat["project"] == "testproj"
        assert chat["workspace"] == "main"
        assert chat["profile"] == "claude"
        assert chat["live"] is True
        assert (
            tmux.get_session_option(env.socket, chat["tmux_session"], "@depot_chat_id")
            == (chat["id"])
        )

        tree = client.get("/api/tree").json()
        (workspace,) = tree["projects"][0]["workspaces"]
        assert [c["id"] for c in workspace["chats"]] == [chat["id"]]
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_close_kills_session_and_stamps_manifest(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)
    try:
        chat = post_json(
            client,
            "/api/chats",
            {"project": "testproj", "workspace": "main", "profile": "claude"},
        ).json()

        response = post_json(client, f"/api/chats/{chat['id']}/close")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, chat["tmux_session"]) is False
        (kept,) = Store(tmp_path / "depot.db").all_chats()
        assert kept.closed_at is not None
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_close_with_session_already_dead_still_stamps(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-gone", "main", "chat-gone"))
    client = launch_client(tmp_path, env)

    response = post_json(client, "/api/chats/uuid-gone/close")

    assert response.status_code == 200
    (kept,) = store.all_chats()
    assert kept.closed_at is not None


def test_close_never_kills_a_session_with_mismatched_tag(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-mine", "main", "chat-taken"))
    subprocess.run(["tmux", "-L", env.socket, "new-session", "-d", "-s", "chat-taken"], check=True)
    subprocess.run(
        ["tmux", "-L", env.socket, "set-option", "-t", "chat-taken", "@depot_chat_id", "other"],
        check=True,
    )
    try:
        client = launch_client(tmp_path, env)

        response = post_json(client, "/api/chats/uuid-mine/close")

        assert response.status_code == 200
        assert tmux.has_session(env.socket, "chat-taken") is True
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


def test_close_unknown_chat_is_404(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    client = launch_client(tmp_path, env)

    assert post_json(client, "/api/chats/no-such/close").status_code == 404


def test_lifespan_reconciles_manifest_at_boot(tmp_path: Path) -> None:
    env = make_env(state_dir=tmp_path)
    store = Store(tmp_path / "depot.db")
    store.add_chat(tree_chat("uuid-stale", "main", "chat-stale"))
    try:
        with make_client(env):
            pass
    finally:
        subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)

    (chat,) = store.all_chats()
    assert chat.closed_at is not None


def test_web_dist_is_served_when_present(tmp_path: Path) -> None:
    dist = tmp_path / "dist"
    dist.mkdir()
    (dist / "index.html").write_text("<html>depot shell</html>")
    env = make_env(state_dir=tmp_path)
    client = TestClient(create_app(env, web_dist=dist), base_url=f"http://localhost:{env.port}")

    assert "depot shell" in client.get("/").text
    assert client.get("/api/health").status_code == 200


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
