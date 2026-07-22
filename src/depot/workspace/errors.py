from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass
class WorkspaceError(Exception):
    code: str
    message: str
    path: str | None = None
    details: dict[str, Any] = field(default_factory=dict)

    def __str__(self) -> str:
        return self.message
