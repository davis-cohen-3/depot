from __future__ import annotations

import os
import sys


def main() -> int | None:
    from depot.cli import run

    return run(
        sys.argv[1:],
        environ=os.environ,
        stdin=sys.stdin,
        stdout=sys.stdout,
        stderr=sys.stderr,
    )


__all__ = ["main"]
