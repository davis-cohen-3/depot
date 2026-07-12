"""Boot reconciliation: manifest vs live tmux sessions, matched by @depot_chat_id."""

from __future__ import annotations

from datetime import datetime, timezone

from depot.daemon import tmux
from depot.daemon.store import Chat, Store


def reconcile(store: Store, socket: str) -> None:
    now = datetime.now(timezone.utc).isoformat()
    live = {
        chat_id: session
        for session, chat_id in tmux.session_chat_ids(socket).items()
        if chat_id is not None
    }
    known: set[str] = set()
    for chat in store.all_chats():
        known.add(chat.id)
        if chat.id in live:
            if chat.closed_at is not None or live[chat.id] != chat.tmux_session:
                store.reopen_chat(chat.id, tmux_session=live[chat.id])
        elif chat.closed_at is None:
            store.close_chat(chat.id, at=now)
    for chat_id, session in live.items():
        if chat_id not in known:
            # Hand-created or lost-manifest session: adopt with what tmux knows —
            # which is only the session name and the tag.
            store.add_chat(
                Chat(
                    id=chat_id,
                    project="",
                    workspace="",
                    profile="",
                    tmux_session=session,
                    created_at=now,
                    closed_at=None,
                )
            )
