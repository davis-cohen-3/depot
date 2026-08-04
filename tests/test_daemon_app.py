from __future__ import annotations

import sqlite3
import subprocess
import uuid
from pathlib import Path
from typing import Iterator

import pytest
import yaml
from fastapi.testclient import TestClient

from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv
from depot.daemon.store import Store


def git(*args: str) -> None:
    subprocess.run(["git", *args], check=True, capture_output=True)


@pytest.fixture
def fixture(tmp_path: Path) -> Iterator[tuple[DaemonEnv, Path, Path]]:
    repo = tmp_path / "repo"
    git("init", "-q", "-b", "main", str(repo))
    git(
        "-C",
        str(repo),
        "-c",
        "user.email=t@t",
        "-c",
        "user.name=t",
        "commit",
        "--allow-empty",
        "-q",
        "-m",
        "init",
    )
    root = tmp_path / "worktrees"
    root.mkdir()
    git("-C", str(repo), "worktree", "add", str(root / "main"), "-b", "worktree-main", "HEAD")
    registry = tmp_path / "projects.yaml"
    registry.write_text(
        yaml.safe_dump(
            {
                "projects": {
                    "depot": {
                        "repo": str(repo),
                        "worktree_root": str(root),
                        "dev_cmd": "sleep 30",
                    }
                },
                "launchers": {"shell": {"launch": "sleep 30", "kind": "terminal"}},
            }
        )
    )
    env = DaemonEnv(
        name="dev",
        socket=f"depot-test-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=tmp_path / "state",
        config_path=registry,
    )
    yield env, registry, root
    subprocess.run(["tmux", "-L", env.socket, "kill-server"], capture_output=True)


HEADERS = {"Host": "localhost:33769", "Origin": "http://localhost:33769"}


def test_operational_tree_and_session_lifecycle(fixture) -> None:
    env, registry, _root = fixture
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        tree = client.get("/api/tree")
        assert tree.status_code == 200
        data = tree.json()
        assert set(data) == {"projects", "unassigned_sessions", "launchers"}
        worktree = data["projects"][0]["worktrees"][0]
        assert set(worktree) == {
            "name",
            "path",
            "branch",
            "dirty",
            "ahead",
            "behind",
            "missing",
            "sessions",
            "dev_app",
        }

        response = client.post(
            "/api/sessions",
            json={"project": "depot", "worktree": "main", "launcher": "shell"},
            headers=HEADERS,
        )
        assert response.status_code == 201
        session = response.json()
        assert session["kind"] == "terminal"
        assert "prompt" not in session
        assert (
            client.post(
                "/api/sessions",
                json={"project": "depot", "worktree": "main", "launcher": "shell", "prompt": "no"},
                headers=HEADERS,
            ).status_code
            == 422
        )
        assert (
            client.post(f"/api/sessions/{session['id']}/close", headers=HEADERS).status_code == 200
        )
        assert Store(env.state_dir / "depot.db").open_sessions() == []


def test_old_semantic_routes_and_missing_origin_are_not_accepted(fixture) -> None:
    env, registry, _root = fixture
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        assert client.get("/api/workspaces/depot/main/memory").status_code == 404
        assert (
            client.post(
                "/api/sessions", json={"project": "depot", "worktree": "main", "launcher": "shell"}
            ).status_code
            == 403
        )
        assert (
            client.post(
                "/api/worktrees", json={"project": "depot", "branch": "feat/x", "base": "HEAD"}
            ).status_code
            == 403
        )


def test_create_file_diff_dev_and_guarded_trash_routes(fixture) -> None:
    env, registry, root = fixture
    (root / "main" / "notes.md").write_text("hello\n")
    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        create = client.post(
            "/api/worktrees",
            json={"project": "depot", "branch": "feat/x", "base": "HEAD"},
            headers=HEADERS,
        )
        assert create.status_code == 201
        assert create.json()["name"] == "x"

        artifact = client.get("/api/worktrees/depot/main/file", params={"path": "notes.md"})
        assert artifact.status_code == 200
        assert artifact.json()["content"] == "hello\n"
        assert (
            client.get(
                "/api/worktrees/depot/main/file", params={"path": "../repo/secret"}
            ).status_code
            == 400
        )
        assert client.get("/api/worktrees/depot/main/diff").status_code == 200

        dev = client.post("/api/dev-apps/depot/main/start", headers=HEADERS)
        assert dev.status_code == 201
        assert dev.json()["state"] == "live"
        assert (
            client.post(
                "/api/worktrees/depot/main/trash", json={"confirmed": True}, headers=HEADERS
            ).status_code
            == 409
        )
        assert client.post("/api/dev-apps/depot/main/stop", headers=HEADERS).status_code == 200

        assert (
            client.post("/api/worktrees/depot/main/trash", json={}, headers=HEADERS).status_code
            == 409
        )
        assert (
            client.post(
                "/api/worktrees/depot/main/trash",
                json={"confirmed": True, "allow_dirty": True},
                headers=HEADERS,
            ).status_code
            == 200
        )
        assert not (root / "main").exists()

        with sqlite3.connect(env.state_dir / "depot.db") as connection:
            assert (
                connection.execute(
                    "SELECT name FROM sqlite_master WHERE name = 'workspaces'"
                ).fetchone()
                is None
            )
