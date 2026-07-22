"""The installed `depot` entry point routes every invocation through the CLI.

Regression guard: `depot project add` used to fall through to the retired
Textual UI because depot.main() only forwarded doctor/install/workspace.
"""

from __future__ import annotations

import io
import sys
import types

import depot
from depot.cli import run


def test_bare_invocation_prints_full_help() -> None:
    stdout = io.StringIO()
    stderr = io.StringIO()

    code = run([], environ={}, stdin=io.StringIO(), stdout=stdout, stderr=stderr)

    assert code == 0
    help_text = stdout.getvalue()
    assert "usage: depot" in help_text
    for surface in ("doctor", "install", "project", "workspace"):
        assert surface in help_text
    assert stderr.getvalue() == ""


def test_main_routes_every_surface_through_the_cli(monkeypatch) -> None:
    calls: list[list[str]] = []

    def fake_run(argv, *, environ, stdin, stdout, stderr) -> int:
        calls.append(list(argv))
        return 0

    monkeypatch.setattr("depot.cli.run", fake_run)
    # A reintroduced legacy fallback would import depot.app — fail loudly, not hang.
    legacy = types.ModuleType("depot.app")

    def _legacy_main() -> None:
        raise AssertionError("legacy Textual UI was launched")

    legacy.main = _legacy_main
    monkeypatch.setitem(sys.modules, "depot.app", legacy)

    surfaces = [
        ["project", "add", "--input", "-"],
        ["doctor"],
        ["install", "--project-root", "."],
        ["workspace", "orient"],
        [],
    ]
    for argv in surfaces:
        monkeypatch.setattr(sys, "argv", ["depot", *argv])
        assert depot.main() == 0

    assert calls == surfaces
