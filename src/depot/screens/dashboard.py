from __future__ import annotations

import asyncio
import os
import subprocess

from rich.text import Text
from textual.app import ComposeResult
from textual.binding import Binding
from textual.screen import Screen
from textual.widgets import Footer, Header, Static, Tree
from textual.widgets.tree import TreeNode

from depot.config import Project
from depot.pr_status import pr_status
from depot.screens.confirm import ConfirmScreen
from depot.screens.logs import LogScreen
from depot.screens.new_worktree import NewWorktreeScreen
from depot.servers import ServerHandle
from depot.worktrees import Worktree, create_worktree, discover, remove_worktree


def _row_label(wt: Worktree, pr: str, dev: str) -> Text:
    status = "dirty*" if wt.dirty else "clean"
    ahead_behind = f"{wt.ahead}↑ {wt.behind}↓"
    text = Text()
    text.append(f"{wt.name:<20}", style="bold yellow" if wt.dirty else "bold")
    text.append(f"{wt.branch:<26}")
    text.append(f"{status:<8}")
    text.append(f"{ahead_behind:<10}")
    text.append(f"{pr:<14}")
    text.append(dev, style="green" if dev.startswith("●") else "dim")
    return text


class DashboardScreen(Screen):
    BINDINGS = [
        Binding("n", "new_worktree", "New"),
        Binding("o", "open_shell", "Open shell"),
        Binding("r", "run_dev", "Run dev"),
        Binding("l", "logs", "Logs"),
        Binding("p", "pr", "PR"),
        Binding("x", "archive", "Archive"),
        Binding("R", "refresh", "Refresh"),
        Binding("q", "quit", "Quit"),
    ]

    def compose(self) -> ComposeResult:
        yield Header()
        tree: Tree[dict] = Tree("workspaces", id="tree")
        tree.root.expand()
        tree.show_root = False
        yield tree
        yield Static("", id="detail")
        yield Footer()

    def on_mount(self) -> None:
        self._wt_nodes: dict[tuple[str, str], TreeNode] = {}
        self.refresh_tree()

    def refresh_tree(self) -> None:
        tree = self.query_one("#tree", Tree)
        tree.root.remove_children()
        self._wt_nodes = {}
        for project in self.app.projects:
            project_node = tree.root.add(
                project.name, data={"kind": "project", "project": project}, expand=True
            )
            for wt in discover(project):
                handle = self.app.server_manager.handle_for(project.name, wt.name)
                dev = "● running" if handle else "○"
                label = _row_label(wt, "…", dev)
                node = project_node.add_leaf(
                    label, data={"kind": "worktree", "worktree": wt, "project": project}
                )
                self._wt_nodes[(project.name, wt.name)] = node
                self.run_worker(self._fetch_pr_status(project, wt), exclusive=False)

    async def _fetch_pr_status(self, project: Project, wt: Worktree) -> None:
        status = await asyncio.to_thread(pr_status, wt.path)
        node = self._wt_nodes.get((project.name, wt.name))
        if node is None:
            return
        handle = self.app.server_manager.handle_for(project.name, wt.name)
        dev = "● running" if handle else "○"
        node.set_label(_row_label(wt, status, dev))

    def _selected(self) -> tuple[Worktree, Project] | None:
        tree = self.query_one("#tree", Tree)
        node = tree.cursor_node
        if node is None or node.data is None or node.data["kind"] != "worktree":
            return None
        return node.data["worktree"], node.data["project"]

    def on_tree_node_highlighted(self, event: Tree.NodeHighlighted) -> None:
        data = event.node.data
        detail = self.query_one("#detail", Static)
        if data and data["kind"] == "worktree":
            wt: Worktree = data["worktree"]
            detail.update(f"{wt.name}  ·  {wt.path}  ·  {data['project'].name}")
        else:
            detail.update("")

    # -- actions --

    def action_new_worktree(self) -> None:
        tree = self.query_one("#tree", Tree)
        node = tree.cursor_node
        project = node.data["project"] if node and node.data else None
        if project is None and self.app.projects:
            project = self.app.projects[0]
        if project is None:
            return

        def handle_branch(branch: str | None) -> None:
            if not branch:
                return
            ok, output = create_worktree(project, branch)
            if ok:
                self.refresh_tree()
            else:
                self.notify(f"Failed: {output}", severity="error", timeout=10)

        self.app.push_screen(NewWorktreeScreen(project), handle_branch)

    def action_open_shell(self) -> None:
        selection = self._selected()
        if selection is None:
            return
        wt, _project = selection
        shell = os.environ.get("SHELL", "/bin/zsh")
        with self.app.suspend():
            subprocess.run([shell], cwd=wt.path)

    def action_run_dev(self) -> None:
        selection = self._selected()
        if selection is None:
            return
        wt, project = selection
        if not project.dev_cmd:
            self.notify(f"{project.name} has no dev_cmd configured", severity="warning")
            return

        if self.app.server_manager.handle_for(project.name, wt.name):
            self.notify(f"Already running in {wt.name}")
            return

        running = self.app.server_manager.running_in_project(project.name)
        if project.single_instance and running:
            other = running[0]

            def on_confirm(ok: bool) -> None:
                if ok:
                    self.run_worker(self._stop_and_start(project, wt, other))

            self.app.push_screen(
                ConfirmScreen(
                    f"{project.name} dev server is running in {other.worktree}. Stop it and start here?",
                    confirm_label="Stop & Start",
                ),
                on_confirm,
            )
            return

        self.run_worker(self._start(project, wt))

    async def _stop_and_start(self, project: Project, wt: Worktree, other: ServerHandle) -> None:
        await self.app.server_manager.stop(other)
        await self._start(project, wt)

    async def _start(self, project: Project, wt: Worktree) -> None:
        await self.app.server_manager.start(project, wt, on_output=self.refresh_tree)
        self.refresh_tree()
        self.notify(f"Dev server started for {wt.name}")

    def action_logs(self) -> None:
        selection = self._selected()
        if selection is None:
            return
        wt, project = selection
        handle = self.app.server_manager.handle_for(project.name, wt.name)
        if handle is None:
            self.notify("No dev server running for this worktree", severity="warning")
            return
        self.app.push_screen(LogScreen(handle))

    def action_pr(self) -> None:
        selection = self._selected()
        if selection is None:
            return
        wt, _project = selection
        with self.app.suspend():
            subprocess.run(["gh", "pr", "create"], cwd=wt.path)
        self.refresh_tree()

    def action_archive(self) -> None:
        selection = self._selected()
        if selection is None:
            return
        wt, project = selection

        def on_confirm(ok: bool) -> None:
            if not ok:
                return
            self.run_worker(self._archive(project, wt))

        self.app.push_screen(
            ConfirmScreen(
                f"Remove worktree {wt.name} ({project.name})? This cannot be undone.",
                confirm_label="Remove",
            ),
            on_confirm,
        )

    async def _archive(self, project: Project, wt: Worktree) -> None:
        handle = self.app.server_manager.handle_for(project.name, wt.name)
        if handle:
            await self.app.server_manager.stop(handle)
        ok, output = remove_worktree(project, wt)
        if ok:
            self.refresh_tree()
        else:
            self.notify(f"Failed: {output}", severity="error", timeout=10)

    def action_refresh(self) -> None:
        self.refresh_tree()
