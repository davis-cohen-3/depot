from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from depot import pr_status


def cp(rc: int, out: str = "", err: str = "") -> subprocess.CompletedProcess[str]:
    return subprocess.CompletedProcess(args=[], returncode=rc, stdout=out, stderr=err)


class FakeGit:
    """Dispatches subprocess.run by argv so create_pr never touches git/gh/network."""

    def __init__(
        self,
        *,
        has_upstream: bool,
        head: str = "feat/x",
        push_rc: int = 0,
        gh_rc: int = 0,
        gh_out: str = "",
        gh_err: str = "",
    ) -> None:
        self.has_upstream = has_upstream
        self.head = head
        self.push_rc = push_rc
        self.gh_rc = gh_rc
        self.gh_out = gh_out
        self.gh_err = gh_err
        self.calls: list[tuple[list[str], dict]] = []

    def __call__(self, cmd, **kwargs):  # type: ignore[no-untyped-def]
        self.calls.append((cmd, kwargs))
        if cmd[:2] == ["git", "rev-parse"] and cmd[-1] == "@{u}":
            return cp(0 if self.has_upstream else 1, "origin/feat\n" if self.has_upstream else "")
        if cmd[:2] == ["git", "rev-parse"] and cmd[-1] == "HEAD":
            return cp(0, f"{self.head}\n")
        if cmd[:2] == ["git", "push"]:
            return cp(self.push_rc, "", "" if self.push_rc == 0 else "push denied")
        if cmd[:3] == ["gh", "pr", "create"]:
            return cp(self.gh_rc, self.gh_out, self.gh_err)
        return cp(0)

    def gh_call(self) -> tuple[list[str], dict] | None:
        return next((c for c in self.calls if c[0][:3] == ["gh", "pr", "create"]), None)


def install(monkeypatch: pytest.MonkeyPatch, fake: FakeGit) -> FakeGit:
    monkeypatch.setattr(pr_status.subprocess, "run", fake)
    return fake


def test_create_pr_with_upstream_skips_push_and_builds_argv(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    fake = install(monkeypatch, FakeGit(has_upstream=True, gh_out="https://gh/o/r/pull/42\n"))

    ok, msg = pr_status.create_pr(Path("/wt"), "my title", "body text")

    assert (ok, msg) == (True, "https://gh/o/r/pull/42")
    assert not any(c[0][:2] == ["git", "push"] for c in fake.calls)
    argv, kwargs = fake.gh_call()
    assert "--title=my title" in argv
    assert argv[argv.index("--body-file") + 1] == "-"
    assert kwargs["input"] == "body text"


def test_create_pr_pushes_when_no_upstream(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(
        monkeypatch, FakeGit(has_upstream=False, head="feat/x", gh_out="https://gh/pull/7\n")
    )

    ok, msg = pr_status.create_pr(Path("/wt"), "t", "")

    assert ok is True
    push = next(c for c in fake.calls if c[0][:2] == ["git", "push"])
    assert push[0] == ["git", "push", "-u", "origin", "feat/x"]


def test_create_pr_maps_gh_failure_to_error(monkeypatch: pytest.MonkeyPatch) -> None:
    install(
        monkeypatch, FakeGit(has_upstream=True, gh_rc=1, gh_err="a pull request already exists")
    )

    ok, msg = pr_status.create_pr(Path("/wt"), "t", "b")

    assert ok is False
    assert "already exists" in msg


def test_create_pr_rejects_detached_head(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(monkeypatch, FakeGit(has_upstream=False, head="HEAD"))

    ok, msg = pr_status.create_pr(Path("/wt"), "t", "b")

    assert ok is False
    assert "detached" in msg.lower()
    assert fake.gh_call() is None


def test_create_pr_maps_push_failure_to_error(monkeypatch: pytest.MonkeyPatch) -> None:
    fake = install(monkeypatch, FakeGit(has_upstream=False, head="feat/x", push_rc=1))

    ok, msg = pr_status.create_pr(Path("/wt"), "t", "b")

    assert ok is False
    assert "denied" in msg
    assert fake.gh_call() is None
