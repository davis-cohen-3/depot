"""ntfy push — outbound-send hotspot. Title-only content policy: the payload is built from
metadata ONLY (state / profile / workspace / chat id), never from session output. The builder's
signature makes leaking pane content structurally impossible — it never receives it.
"""

from __future__ import annotations

import urllib.request
from dataclasses import dataclass
from typing import Callable

_TIMEOUT = 5.0

# Human labels for the two attention transitions we push on. Metadata only.
_STATE_LABELS = {"needs-input": "needs input", "done": "done"}


@dataclass(frozen=True)
class Notification:
    title: str
    message: str
    click: str | None


def build_notification(
    *, state: str, profile: str, workspace: str, chat_id: str, ts_host: str | None
) -> Notification:
    return Notification(
        title=f"{profile} · {workspace}",
        message=_STATE_LABELS.get(state, state),
        click=f"https://{ts_host}/chat/{chat_id}" if ts_host else None,
    )


def post_ntfy(
    server: str,
    topic: str,
    note: Notification,
    opener: Callable[..., object] = urllib.request.urlopen,
) -> bool:
    headers = {"Title": note.title}
    if note.click:
        headers["Click"] = note.click
    request = urllib.request.Request(
        f"{server.rstrip('/')}/{topic}", data=note.message.encode(), headers=headers
    )
    try:
        with opener(request, timeout=_TIMEOUT) as response:
            return 200 <= getattr(response, "status", 0) < 300
    except Exception:
        # A push failure must never crash the classifier loop.
        return False
