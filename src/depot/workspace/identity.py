from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from depot.daemon.store import Store
from depot.workspace.codec import parse_workspace
from depot.workspace.errors import WorkspaceError
from depot.workspace.paths import git_common_dir, git_worktree_root
from depot.workspace.validate import validate_workspace


@dataclass(frozen=True)
class WorkspaceIdentity:
    status: str
    memory_id: str | None
    registry_id: str | None
    ready: bool
    error: str | None = None


@dataclass(frozen=True)
class WorkspaceRepair:
    action: str
    safe_to_apply: bool
    applied: bool
    memory_id: str | None
    registry_id: str | None
    blockers: tuple[str, ...] = ()


class WorkspaceIdentityResolver:
    def __init__(self, registry: Store) -> None:
        self.registry = registry

    def inspect(self, *, root: Path, project: str, name: str) -> WorkspaceIdentity:
        worktree = git_worktree_root(root)
        memory_path = worktree / ".workspace"
        map_path = memory_path / "workspace.md"
        registered = self.registry.workspace_for_pair(project, name)
        if map_path.is_file():
            try:
                workspace = parse_workspace(map_path.read_text(encoding="utf-8"))
            except WorkspaceError as error:
                return WorkspaceIdentity(
                    status="invalid-memory",
                    memory_id=None,
                    registry_id=registered.id if registered is not None else None,
                    ready=False,
                    error=error.message,
                )
            validation = validate_workspace(worktree)
            if not validation.valid:
                return WorkspaceIdentity(
                    status="invalid-memory",
                    memory_id=workspace.workspace_id,
                    registry_id=registered.id if registered is not None else None,
                    ready=False,
                    error=validation.issues[0].code,
                )
            by_id = self.registry.get_workspace(workspace.workspace_id)
            if (
                by_id is not None
                and by_id.retired_at is None
                and (registered is None or registered.id != by_id.id)
            ):
                return WorkspaceIdentity(
                    status="duplicate-id",
                    memory_id=workspace.workspace_id,
                    registry_id=registered.id if registered is not None else by_id.id,
                    ready=False,
                    error="durable workspace identity is already registered elsewhere",
                )
            if registered is not None and registered.id == workspace.workspace_id:
                if (
                    registered.worktree_path is not None
                    and Path(registered.worktree_path).resolve() != worktree
                ):
                    return WorkspaceIdentity(
                        status="conflict",
                        memory_id=workspace.workspace_id,
                        registry_id=registered.id,
                        ready=False,
                        error="registered worktree path does not match",
                    )
                return WorkspaceIdentity(
                    status="aligned",
                    memory_id=workspace.workspace_id,
                    registry_id=registered.id,
                    ready=True,
                )
            if registered is not None:
                return WorkspaceIdentity(
                    status="conflict",
                    memory_id=workspace.workspace_id,
                    registry_id=registered.id,
                    ready=False,
                )
            return WorkspaceIdentity(
                status="memory-unregistered",
                memory_id=workspace.workspace_id,
                registry_id=None,
                ready=False,
            )
        if memory_path.exists() or memory_path.is_symlink():
            validation = validate_workspace(worktree)
            return WorkspaceIdentity(
                status="invalid-memory",
                memory_id=None,
                registry_id=registered.id if registered is not None else None,
                ready=False,
                error=validation.issues[0].code,
            )
        if registered is not None:
            return WorkspaceIdentity(
                status="registry-only",
                memory_id=None,
                registry_id=registered.id,
                ready=True,
            )
        return WorkspaceIdentity(
            status="unregistered",
            memory_id=None,
            registry_id=None,
            ready=False,
        )

    def ensure(
        self,
        *,
        root: Path,
        project: str,
        name: str,
        registered_at: str,
    ) -> WorkspaceIdentity:
        identity = self.inspect(root=root, project=project, name=name)
        if identity.status == "unregistered":
            worktree = git_worktree_root(root)
            self.registry.ensure_legacy_workspace(
                project=project,
                name=name,
                repo_path=str(git_common_dir(worktree).parent),
                worktree_path=str(worktree),
                registered_at=registered_at,
            )
            return self.inspect(root=root, project=project, name=name)
        if identity.status != "memory-unregistered":
            return identity
        worktree = git_worktree_root(root)
        workspace = parse_workspace(
            (worktree / ".workspace" / "workspace.md").read_text(encoding="utf-8")
        )
        self.registry.ensure_workspace(
            workspace_id=workspace.workspace_id,
            project=project,
            name=name,
            repo_path=str(git_common_dir(worktree).parent),
            worktree_path=str(worktree),
            registered_at=workspace.created_at,
            initialized_at=workspace.created_at,
        )
        return self.inspect(root=root, project=project, name=name)

    def require_actor(self, *, root: Path, workspace_id: str, chat_id: str) -> None:
        worktree = git_worktree_root(root)
        map_path = worktree / ".workspace" / "workspace.md"
        if not map_path.is_file():
            raise WorkspaceError(
                "workspace_identity_mismatch",
                "the targeted workspace has no durable identity",
                str(map_path),
            )
        workspace = parse_workspace(map_path.read_text(encoding="utf-8"))
        if workspace.workspace_id != workspace_id:
            raise WorkspaceError(
                "workspace_identity_mismatch",
                "the calling chat belongs to a different workspace",
                str(map_path),
                {
                    "actor_workspace_id": workspace_id,
                    "memory_workspace_id": workspace.workspace_id,
                },
            )
        chat = self.registry.get_chat(chat_id)
        if chat is None or chat.workspace_id != workspace_id:
            raise WorkspaceError(
                "workspace_identity_mismatch",
                "the calling chat is not bound to this workspace identity",
                str(map_path),
            )
        registered = self.registry.get_workspace(workspace_id)
        if registered is None or (
            registered.worktree_path is not None
            and Path(registered.worktree_path).resolve() != worktree
        ):
            raise WorkspaceError(
                "workspace_identity_mismatch",
                "the calling chat workspace is not registered to this worktree",
                str(map_path),
            )

    def repair(
        self,
        *,
        root: Path,
        project: str,
        name: str,
        applied_at: str,
        apply: bool,
    ) -> WorkspaceRepair:
        identity = self.inspect(root=root, project=project, name=name)
        if identity.status == "conflict":
            same_identity = identity.memory_id == identity.registry_id
            blockers = []
            if any(
                chat.workspace_id == identity.registry_id for chat in self.registry.open_chats()
            ):
                blockers.append("open-chats")
            setup = (
                self.registry.latest_setup_run(identity.registry_id)
                if identity.registry_id is not None
                else None
            )
            if setup is not None and setup.status == "running":
                blockers.append("running-setup")
            applied = False
            if apply and not blockers:
                worktree = git_worktree_root(root)
                workspace = parse_workspace(
                    (worktree / ".workspace" / "workspace.md").read_text(encoding="utf-8")
                )
                assert identity.registry_id is not None
                try:
                    if same_identity:
                        self.registry.relocate_workspace_identity(
                            workspace_id=workspace.workspace_id,
                            project=project,
                            name=name,
                            repo_path=str(git_common_dir(worktree).parent),
                            worktree_path=str(worktree),
                        )
                    else:
                        self.registry.replace_workspace_identity(
                            old_workspace_id=identity.registry_id,
                            new_workspace_id=workspace.workspace_id,
                            project=project,
                            name=name,
                            repo_path=str(git_common_dir(worktree).parent),
                            worktree_path=str(worktree),
                            registered_at=workspace.created_at,
                            initialized_at=workspace.created_at,
                            retired_at=applied_at,
                        )
                except ValueError as error:
                    raise WorkspaceError(
                        "workspace_repair_changed",
                        "workspace identity changed while repair was applying",
                        str(worktree / ".workspace" / "workspace.md"),
                        {"reason": str(error)},
                    ) from error
                applied = True
            return WorkspaceRepair(
                action=(
                    "update-registration-path" if same_identity else "retire-conflict-and-register"
                ),
                safe_to_apply=not blockers,
                applied=applied,
                memory_id=identity.memory_id,
                registry_id=identity.registry_id,
                blockers=tuple(blockers),
            )
        return WorkspaceRepair(
            action="none",
            safe_to_apply=False,
            applied=False,
            memory_id=identity.memory_id,
            registry_id=identity.registry_id,
        )
