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
    # `known` spans every id ever (incl. tombstoned) so a lingering tagged session is not
    # re-adopted into a PK conflict; only non-tombstoned chats are reopened/closed here.
    known = {chat.id for chat in store.all_chats()}
    for chat in store.manifest_chats():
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
                    workspace_id=tmux.get_session_option(socket, session, "@depot_workspace_id"),
                )
            )


def prune_archived_workspaces(store: Store, live_worktree_pairs: set[tuple[str, str]]) -> None:
    """Boot GC: drop archived rows for workspaces genuinely gone (no worktree, no open chat)."""
    open_pairs = {(chat.project, chat.workspace) for chat in store.open_chats()}
    for pair in store.archived_workspaces():
        if pair not in live_worktree_pairs and pair not in open_pairs:
            store.unarchive_workspace(*pair)
