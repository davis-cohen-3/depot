"""Dump the daemon's OpenAPI document — the source `web/src/api-types.ts` is generated from.

Pure by construction: building the app only registers routes. Every side effect the daemon has
(tmux server, SQLite file, listening socket) lives in its lifespan or its handlers, and neither
runs here — so this is safe to call from the quality gate on a machine with no daemon.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from depot.daemon.app import create_default_app

DO_NOT_EDIT = "DO NOT EDIT — generated from the FastAPI route models by scripts/contract-sync.sh"


def openapi_document() -> dict[str, Any]:
    return {"x-generated": DO_NOT_EDIT, **create_default_app().openapi()}


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print("usage: python -m depot.daemon.schema <out.json>", file=sys.stderr)
        return 2
    out = Path(argv[0])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(openapi_document(), indent=2) + "\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
