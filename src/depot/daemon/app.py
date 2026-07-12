"""FastAPI app factory for the Depot daemon."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from dataclasses import asdict
from pathlib import Path
from typing import AsyncIterator

from fastapi import FastAPI

from depot import worktrees
from depot.config import DEFAULT_CONFIG_PATH, load_projects
from depot.daemon import tmux
from depot.daemon.env import DaemonEnv, resolve_env
from depot.daemon.middleware import OriginHostGuard
from depot.daemon.reconcile import reconcile
from depot.daemon.store import Chat, Store

SERVER_OPTIONS = (("window-size", "latest"), ("aggressive-resize", "on"))


def create_app(env: DaemonEnv, projects_path: Path | None = None) -> FastAPI:
    registry_path = projects_path or DEFAULT_CONFIG_PATH

    def store() -> Store:
        return Store(env.state_dir / "depot.db")

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        env.state_dir.mkdir(parents=True, exist_ok=True)
        tmux.ensure_server(env.socket)
        for option, value in SERVER_OPTIONS:
            tmux.set_global_option(env.socket, option, value)
        reconcile(store(), env.socket)
        yield

    app = FastAPI(lifespan=lifespan)
    app.add_middleware(
        OriginHostGuard,
        allowed_origins=env.allowed_origins,
        allowed_hosts=env.allowed_hosts,
    )

    @app.get("/api/health")
    def health() -> dict[str, object]:
        return {
            "status": "ok",
            "env": env.name,
            "socket": env.socket,
            "port": env.port,
            "tmux_alive": tmux.server_alive(env.socket),
        }

    @app.get("/api/tree")
    def tree() -> dict[str, object]:
        live_ids = {chat_id for chat_id in tmux.session_chat_ids(env.socket).values() if chat_id}
        open_chats = store().open_chats()
        registry = load_projects(registry_path)
        known_projects = {project.name for project in registry}
        # Adopted chats carry no project — surface them rather than dropping them.
        unassigned = [chat for chat in open_chats if chat.project not in known_projects]
        projects = []
        for project in registry:
            chats_by_workspace: dict[str, list[Chat]] = {}
            for chat in open_chats:
                if chat.project == project.name:
                    chats_by_workspace.setdefault(chat.workspace, []).append(chat)
            workspaces = []
            for wt in worktrees.discover(project):
                workspaces.append(
                    {
                        "name": wt.name,
                        "path": str(wt.path),
                        "branch": wt.branch,
                        "dirty": wt.dirty,
                        "ahead": wt.ahead,
                        "behind": wt.behind,
                        "missing": False,
                        "chats": _chat_dicts(chats_by_workspace.pop(wt.name, []), live_ids),
                    }
                )
            for name, chats in sorted(chats_by_workspace.items()):
                # Open chats whose worktree vanished must stay visible in the tree.
                workspaces.append(
                    {
                        "name": name,
                        "path": None,
                        "branch": None,
                        "dirty": None,
                        "ahead": None,
                        "behind": None,
                        "missing": True,
                        "chats": _chat_dicts(chats, live_ids),
                    }
                )
            projects.append(
                {"name": project.name, "repo": str(project.repo), "workspaces": workspaces}
            )
        return {"projects": projects, "unassigned": _chat_dicts(unassigned, live_ids)}

    return app


def _chat_dicts(chats: list[Chat], live_ids: set[str]) -> list[dict[str, object]]:
    return [{**asdict(chat), "live": chat.id in live_ids} for chat in chats]


def create_default_app() -> FastAPI:
    # uvicorn --reload factory entrypoint; env still resolves only via resolve_env
    return create_app(resolve_env(os.environ))
