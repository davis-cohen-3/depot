"""Run the daemon: `python -m depot.daemon [--reload]`."""

from __future__ import annotations

import os
import sys

import uvicorn

from depot.daemon.env import resolve_env


def main() -> None:
    env = resolve_env(os.environ)
    uvicorn.run(
        "depot.daemon.app:create_default_app",
        factory=True,
        host="127.0.0.1",
        port=env.port,
        reload="--reload" in sys.argv[1:],
    )


if __name__ == "__main__":
    main()
