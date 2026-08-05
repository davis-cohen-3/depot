"""Reconcile the operational session registry with tagged tmux live truth."""

from __future__ import annotations

from datetime import datetime, timezone

from depot.daemon import tmux
from depot.daemon.store import Session, Store


def reconcile(store: Store, socket: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    tags = tmux.session_tags(socket)
    live: dict[str, tuple[str, str]] = {}
    for session_name, tag in tags.items():
        if tag.session_id and tag.kind in {"agent", "terminal"}:
            live[tag.session_id] = (session_name, tag.kind)
        elif tag.legacy_id:
            # Old tmux tags are read once so a daemon upgrade does not lose an attachable process.
            # The kind option is human-editable live truth; anything unrecognized adopts as
            # "agent" instead of crashing boot inside lifespan.
            kind = tag.kind if tag.kind in {"agent", "terminal"} else "agent"
            live[tag.legacy_id] = (session_name, kind)

    sessions = store.all_sessions()
    known_ids = {session.id for session in sessions}
    for session in sessions:
        attached = live.get(session.id)
        if attached is None:
            if session.closed_at is None:
                store.close_session(session.id, at=now)
            continue
        session_name, _kind = attached
        if session.closed_at is not None or session.tmux_session != session_name:
            store.reopen_session(session.id, tmux_session=session_name, at=now)
        else:
            store.touch_session(session.id, at=now)

    for session_id, (session_name, kind) in live.items():
        if session_id in known_ids:
            continue
        store.add_session(
            Session(
                id=session_id,
                project="",
                worktree="",
                tmux_session=session_name,
                launcher="",
                provider=None,
                kind=kind,
                created_at=now,
                closed_at=None,
                last_seen_at=now,
            )
        )
