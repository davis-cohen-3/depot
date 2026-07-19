from __future__ import annotations

import os
import sys


def main() -> int | None:
    if len(sys.argv) > 1 and sys.argv[1] in {"doctor", "install", "workspace"}:
        from depot.cli import run

        return run(
            sys.argv[1:],
            environ=os.environ,
            stdin=sys.stdin,
            stdout=sys.stdout,
            stderr=sys.stderr,
        )
    from depot.app import main as legacy_main

    return legacy_main()


__all__ = ["main"]
