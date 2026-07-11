"""Origin/Host guard — any website can attempt http/ws to 127.0.0.1:<port>."""

from __future__ import annotations

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send


class OriginHostGuard:
    def __init__(
        self, app: ASGIApp, allowed_origins: frozenset[str], allowed_hosts: frozenset[str]
    ) -> None:
        self.app = app
        self.allowed_origins = allowed_origins
        self.allowed_hosts = allowed_hosts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        headers = {
            key.decode("latin-1").lower(): value.decode("latin-1")
            for key, value in scope["headers"]
        }
        origin = headers.get("origin")
        if origin is not None and origin not in self.allowed_origins:
            await self._reject(scope, receive, send)
            return
        if headers.get("host") not in self.allowed_hosts:
            await self._reject(scope, receive, send)
            return
        await self.app(scope, receive, send)

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = PlainTextResponse("forbidden origin or host", status_code=403)
        await response(scope, receive, send)
