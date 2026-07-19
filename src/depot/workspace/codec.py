from __future__ import annotations

import re

import yaml

from depot.workspace.errors import WorkspaceError
from depot.workspace.models import WorkspaceMap

_METADATA_KEYS = {"schema", "workspace_id", "state", "created_at", "updated_at"}
_STATES = {"active", "blocked", "completed", "abandoned"}
_SECTIONS = (
    "Objective",
    "Active documents",
    "Current position",
    "Next milestone",
    "Blockers",
    "Recent records",
)


def _render_list(items: tuple[str, ...]) -> str:
    return "\n".join(f"- {item}" for item in items) if items else "None."


def _parse_list(value: str) -> tuple[str, ...]:
    if value == "None.":
        return ()
    return tuple(line[2:] for line in value.splitlines() if line.startswith("- "))


def render_checkpoint(
    *,
    author: str,
    progress: str,
    current_position: str,
    next_milestone: str,
    blockers: tuple[str, ...],
    related: tuple[str, ...],
) -> str:
    metadata = yaml.safe_dump({"author": author}, sort_keys=False).rstrip()
    sections = (
        ("Progress", progress),
        ("Resulting position", current_position),
        ("Next milestone", next_milestone),
        ("Blockers", _render_list(blockers)),
        ("Related", _render_list(related)),
    )
    body = "\n\n".join(f"## {heading}\n\n{value}" for heading, value in sections)
    return f"---\n{metadata}\n---\n\n# Checkpoint\n\n{body}\n"


def render_workspace(workspace: WorkspaceMap) -> str:
    metadata = yaml.safe_dump(
        {
            "schema": workspace.schema,
            "workspace_id": workspace.workspace_id,
            "state": workspace.state,
            "created_at": workspace.created_at,
            "updated_at": workspace.updated_at,
        },
        sort_keys=False,
    ).rstrip()
    sections = {
        "Objective": workspace.objective,
        "Active documents": _render_list(workspace.active_documents),
        "Current position": workspace.current_position,
        "Next milestone": workspace.next_milestone,
        "Blockers": _render_list(workspace.blockers),
        "Recent records": _render_list(workspace.recent_records),
    }
    body = "\n\n".join(f"## {heading}\n\n{sections[heading]}" for heading in _SECTIONS)
    return f"---\n{metadata}\n---\n\n# {workspace.title}\n\n{body}\n"


def parse_workspace(text: str) -> WorkspaceMap:
    if not text.startswith("---\n"):
        raise WorkspaceError("invalid_workspace", "workspace metadata is missing")
    metadata_text, marker, body = text[4:].partition("\n---\n")
    if not marker:
        raise WorkspaceError("invalid_workspace", "workspace metadata is unterminated")
    try:
        metadata = yaml.safe_load(metadata_text)
    except yaml.YAMLError as error:
        raise WorkspaceError("invalid_workspace", "workspace metadata is invalid") from error
    if not isinstance(metadata, dict) or set(metadata) != _METADATA_KEYS:
        raise WorkspaceError("invalid_workspace", "workspace metadata fields are invalid")
    if metadata["state"] not in _STATES:
        raise WorkspaceError("invalid_workspace", "workspace state is invalid")
    match = re.fullmatch(r"\n# ([^\n]+)\n\n(.+)\n", body, re.DOTALL)
    if match is None:
        raise WorkspaceError("invalid_workspace", "workspace body is invalid")
    title, section_text = match.groups()
    parts = re.split(r"^## ([^\n]+)\n\n", section_text, flags=re.MULTILINE)
    headings = tuple(parts[index] for index in range(1, len(parts), 2))
    if headings != _SECTIONS:
        raise WorkspaceError("invalid_workspace", "workspace headings are invalid")
    sections = {parts[index]: parts[index + 1].rstrip("\n") for index in range(1, len(parts), 2)}
    return WorkspaceMap(
        schema=metadata["schema"],
        workspace_id=metadata["workspace_id"],
        state=metadata["state"],
        created_at=metadata["created_at"],
        updated_at=metadata["updated_at"],
        title=title,
        objective=sections["Objective"],
        active_documents=_parse_list(sections["Active documents"]),
        current_position=sections["Current position"],
        next_milestone=sections["Next milestone"],
        blockers=_parse_list(sections["Blockers"]),
        recent_records=_parse_list(sections["Recent records"]),
    )
