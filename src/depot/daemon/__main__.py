"""Run the daemon: `python -m depot.daemon [--reload]`."""

from __future__ import annotations

import asyncio
import os
import sys

import uvicorn
from uvicorn import Config, Server

from depot.daemon.app import build_pair
from depot.daemon.env import REMOTE_GATEWAY_PORT, DaemonEnv, resolve_env


def _run_single(env: DaemonEnv, *, gateway: bool, reload: bool) -> None:
    target = (
        "depot.daemon.app:create_default_gateway_app"
        if gateway
        else "depot.daemon.app:create_default_app"
    )
    port = REMOTE_GATEWAY_PORT if gateway else env.port
    uvicorn.run(target, factory=True, host="127.0.0.1", port=port, reload=reload)


async def _run_pair(env: DaemonEnv) -> None:
    # Built here rather than named as import strings: uvicorn would call each factory itself,
    # giving the two listeners separate buses and lock sets, so a launch or trash from the phone
    # never reached a desktop tab and the trash-vs-dev-start exclusion held only within one.
    loopback, gateway = build_pair(env)
    configs = [
        Config(loopback, host="127.0.0.1", port=env.port),
        Config(gateway, host="127.0.0.1", port=REMOTE_GATEWAY_PORT),
    ]
    await asyncio.gather(*(Server(config).serve() for config in configs))


def main() -> None:
    env = resolve_env(os.environ)
    arguments = sys.argv[1:]
    gateway = "--gateway" in arguments
    reload = "--reload" in arguments
    if gateway and reload:
        raise SystemExit("--gateway cannot be combined with --reload")
    if gateway:
        _run_single(env, gateway=True, reload=False)
    elif env.name == "prod" and env.ts_owner_login is not None:
        asyncio.run(_run_pair(env))
    else:
        _run_single(env, gateway=False, reload=reload)


if __name__ == "__main__":
    main()
