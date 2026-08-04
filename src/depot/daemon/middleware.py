"""Origin/Host guard — any website can attempt http/ws to 127.0.0.1:<port>."""

from __future__ import annotations

from starlette.responses import PlainTextResponse
from starlette.types import ASGIApp, Receive, Scope, Send

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
TAILSCALE_USER_LOGIN = b"tailscale-user-login"


class TailscaleIdentityGuard:
    """Require the identity asserted by Tailscale Serve on the remote listener.

    This middleware is installed only on the dedicated remote gateway.  The ordinary daemon
    listener deliberately remains a loopback-local trust boundary, while every request that
    arrives through the gateway must carry exactly one, well-formed owner identity before the
    application sees it.
    """

    def __init__(self, app: ASGIApp, owner_login: str) -> None:
        if not _valid_identity(owner_login):
            raise ValueError("DEPOT_TS_OWNER_LOGIN must be a non-empty header-safe value")
        self.app = app
        self.owner_login = owner_login

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] not in ("http", "websocket"):
            await self.app(scope, receive, send)
            return
        values = [value for key, value in scope["headers"] if key.lower() == TAILSCALE_USER_LOGIN]
        if len(values) != 1 or not self._matches(values[0]):
            await self._reject(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _matches(self, value: bytes) -> bool:
        try:
            identity = value.decode("utf-8")
        except UnicodeDecodeError:
            return False
        return _valid_identity(identity) and identity == self.owner_login

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = PlainTextResponse("forbidden Tailscale identity", status_code=403)
        await response(scope, receive, send)


def _valid_identity(value: str) -> bool:
    return (
        bool(value)
        and value == value.strip()
        and all("\x20" <= character <= "\x7e" for character in value)
    )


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
        if not self._allowed(scope):
            await self._reject(scope, receive, send)
            return
        await self.app(scope, receive, send)

    def _allowed(self, scope: Scope) -> bool:
        origins = self._header_values(scope, b"origin")
        hosts = self._header_values(scope, b"host")
        if len(origins) > 1 or len(hosts) > 1:
            return False
        host = hosts[0] if hosts else None
        if host not in self.allowed_hosts:
            return False
        if not origins:
            # Browsers always send Origin on WS upgrades and unsafe methods; its
            # absence is only legitimate for safe-method requests (curl, top-level
            # navigation), which must stay side-effect-free.
            return scope["type"] == "http" and scope["method"] in SAFE_METHODS
        return origins[0] in self.allowed_origins

    @staticmethod
    def _header_values(scope: Scope, name: bytes) -> list[str]:
        return [value.decode("latin-1") for key, value in scope["headers"] if key.lower() == name]

    async def _reject(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1008})
            return
        response = PlainTextResponse("forbidden origin or host", status_code=403)
        await response(scope, receive, send)
