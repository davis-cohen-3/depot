from __future__ import annotations

import pytest

from depot.workspace.codec import parse_workspace, render_workspace
from depot.workspace.errors import WorkspaceError
from depot.workspace.models import WorkspaceMap


def workspace_map(**changes: object) -> WorkspaceMap:
    values: dict[str, object] = {
        "schema": 1,
        "workspace_id": "019f77bb-7f19-77a3-9252-2b057256faa7",
        "state": "active",
        "created_at": "2026-07-18T20:30:00.000000Z",
        "updated_at": "2026-07-18T20:30:00.000000Z",
        "title": "Depot workspace memory",
        "objective": "Make workspace context survive native agent chats.",
        "active_documents": (),
        "current_position": "Workspace initialized.",
        "next_milestone": "Choose the first implementation task.",
        "blockers": (),
        "recent_records": (),
    }
    values.update(changes)
    return WorkspaceMap(**values)  # type: ignore[arg-type]


def test_workspace_map_round_trips_the_minimal_contract() -> None:
    workspace = workspace_map()

    rendered = render_workspace(workspace)

    assert parse_workspace(rendered) == workspace


def test_workspace_map_rejects_unknown_metadata() -> None:
    workspace = workspace_map()
    text = render_workspace(workspace).replace("state: active", "state: active\nowner: depot")

    with pytest.raises(WorkspaceError) as raised:
        parse_workspace(text)

    assert raised.value.code == "invalid_workspace"


def test_workspace_map_rejects_unknown_lifecycle_state() -> None:
    text = render_workspace(workspace_map(state="paused"))

    with pytest.raises(WorkspaceError) as raised:
        parse_workspace(text)

    assert raised.value.code == "invalid_workspace"
