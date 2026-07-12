"""FastAPI app factory for the Depot daemon."""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from typing import AsyncIterator

from fastapi import FastAPI

from depot.daemon import tmux
from depot.daemon.env import DaemonEnv, resolve_env
from depot.daemon.middleware import OriginHostGuard

SERVER_OPTIONS = (("window-size", "latest"), ("aggressive-resize", "on"))


def create_app(env: DaemonEnv) -> FastAPI:
    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        tmux.ensure_server(env.socket)
        for option, value in SERVER_OPTIONS:
            tmux.set_global_option(env.socket, option, value)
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

    return app


def create_default_app() -> FastAPI:
    # uvicorn --reload factory entrypoint; env still resolves only via resolve_env
    return create_app(resolve_env(os.environ))
