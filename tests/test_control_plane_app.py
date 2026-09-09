from __future__ import annotations

import subprocess
import uuid
from pathlib import Path

import yaml
from fastapi.testclient import TestClient

from depot.daemon.app import create_app
from depot.daemon.env import DaemonEnv
from depot.daemon.store import Store


def make_worktree(repo: Path, root: Path, name: str) -> Path:
    """A real linked worktree of `repo`.

    `discover` refuses a checkout whose git common dir is not the project's, so a standalone
    `git init` under the root is invisible to the tree (audit D9) and cannot stand in here.
    """
    if not repo.exists():
        repo.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", "-b", "trunk", str(repo)], check=True)
        subprocess.run(
            [
                "git",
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
            ],
            check=True,
        )
    root.mkdir(parents=True, exist_ok=True)
    path = root / name
    subprocess.run(
        ["git", "-C", str(repo), "worktree", "add", "-q", "-b", name, str(path)], check=True
    )
    return path


def write_registry(tmp_path: Path, worktree_root: Path) -> Path:
    path = tmp_path / "projects.yaml"
    path.write_text(
        yaml.safe_dump(
            {
                "projects": {
                    "testproj": {
                        "repo": str(tmp_path / "repo"),
                        "worktree_root": str(worktree_root),
                        "dev_cmd": "sleep 30",
                    }
                },
                "launchers": {
                    "native": {
                        "launch": "sleep 30",
                        "provider": "native",
                        "kind": "agent",
                    },
                    "shell": {"launch": "sleep 30", "kind": "terminal"},
                },
            }
        )
    )
    return path


def make_env(tmp_path: Path) -> DaemonEnv:
    return DaemonEnv(
        name="dev",
        socket=f"control-plane-{uuid.uuid4().hex[:8]}",
        port=33769,
        state_dir=tmp_path / "state",
    )


def test_tree_and_session_routes_use_operational_contract(tmp_path: Path) -> None:
    root = tmp_path / "worktrees"
    make_worktree(tmp_path / "repo", root, "main")
    registry = write_registry(tmp_path, root)
    env = make_env(tmp_path)

    with TestClient(
        create_app(env, projects_path=registry), base_url="http://localhost:33769"
    ) as client:
        headers = {"Origin": "http://localhost:33769"}
        tree = client.get("/api/tree")
        assert tree.status_code == 200
        data = tree.json()
        assert set(data) == {"projects", "unassigned_sessions", "launchers"}
        assert set(data["projects"][0]) == {"name", "repo", "dev", "worktrees"}
        worktree = data["projects"][0]["worktrees"][0]
        assert worktree["sessions"] == []
        assert "memory_initialized" not in worktree

        response = client.post(
            "/api/sessions",
            json={"project": "testproj", "worktree": "main", "launcher": "native"},
            headers=headers,
        )
        assert response.status_code == 201
        session = response.json()
        assert session["launcher"] == "native"
        assert session["provider"] == "native"
        assert session["kind"] == "agent"
        assert (
            client.post(
                "/api/sessions",
                json={
                    "project": "testproj",
                    "worktree": "main",
                    "launcher": "native",
                    "prompt": "must be rejected",
                },
                headers=headers,
            ).status_code
            == 422
        )
        assert (
            client.post(f"/api/sessions/{session['id']}/close", headers=headers).status_code == 200
        )
        assert Store(env.state_dir / "depot.db").open_sessions() == []
