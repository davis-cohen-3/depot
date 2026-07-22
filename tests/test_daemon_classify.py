from __future__ import annotations


from depot.daemon.classify import classify, patterns_for, strip_ansi

CLAUDE = [r"\?\s*for shortcuts"]


def call(**overrides) -> str:
    args = dict(
        pane_dead=False,
        exit_status=None,
        tail="",
        last_output_at=100.0,
        now=100.0,
        patterns=CLAUDE,
        idle_seconds=10.0,
    )
    args.update(overrides)
    return classify(**args)


def test_dead_pane_with_zero_exit_is_done() -> None:
    assert call(pane_dead=True, exit_status=0) == "done"


def test_dead_pane_with_nonzero_exit_is_crashed() -> None:
    assert call(pane_dead=True, exit_status=1) == "crashed"


def test_dead_pane_with_unknown_exit_is_done() -> None:
    assert call(pane_dead=True, exit_status=None) == "done"


def test_dead_state_wins_even_when_prompt_matches() -> None:
    assert call(pane_dead=True, exit_status=0, tail="? for shortcuts") == "done"


def test_recent_output_is_running() -> None:
    assert call(last_output_at=100.0, now=105.0) == "running"


def test_no_output_yet_is_running() -> None:
    assert call(last_output_at=None, now=100.0) == "running"


def test_quiet_beyond_threshold_with_prompt_is_needs_input() -> None:
    assert call(last_output_at=100.0, now=120.0, tail="stuff\n? for shortcuts · ←") == "needs-input"


def test_quiet_codex_rest_screen_is_needs_input() -> None:
    tail = (
        "› Run /review on my current changes\n\n"
        "  gpt-5.6-sol medium · ~/workspaces/harness/depot-dogfood-1\n"
    )

    state = call(
        last_output_at=100.0,
        now=120.0,
        tail=tail,
        patterns=patterns_for("/Applications/ChatGPT.app/Contents/Resources/codex"),
    )

    assert state == "needs-input"


def test_quiet_beyond_threshold_without_prompt_is_idle() -> None:
    assert call(last_output_at=100.0, now=120.0, tail="still working on it") == "idle"


def test_idle_threshold_boundary_is_inclusive() -> None:
    assert call(last_output_at=100.0, now=110.0, tail="nothing here") == "idle"


def test_just_under_threshold_is_running() -> None:
    assert call(last_output_at=100.0, now=109.9, tail="? for shortcuts") == "running"


def test_prompt_match_survives_ansi_escapes_in_tail() -> None:
    tail = "\x1b[2m? for shortcuts\x1b[0m · \x1b[36m← for agents\x1b[0m"
    assert call(last_output_at=100.0, now=200.0, tail=tail) == "needs-input"


def test_patterns_key_off_launch_binary_not_profile_name() -> None:
    # arg-mode and send_keys profiles both run `claude` — both must get claude's patterns,
    # regardless of the profile's arbitrary name.
    assert patterns_for("claude {prompt}") == patterns_for("claude")
    assert patterns_for("claude {prompt}")  # non-empty


def test_patterns_resolve_through_an_absolute_path() -> None:
    assert patterns_for("/opt/homebrew/bin/claude --resume") == patterns_for("claude")


def test_patterns_for_auto_launch_use_provider_identity() -> None:
    assert patterns_for("auto", provider="codex") == patterns_for("codex")


def test_patterns_for_unknown_binary_is_empty() -> None:
    assert patterns_for("zsh") == []
    assert patterns_for("") == []


def test_strip_ansi_removes_csi_sequences() -> None:
    assert strip_ansi("\x1b[1m\x1b[31mred\x1b[0m text") == "red text"


def test_strip_ansi_removes_private_mode_and_osc_sequences() -> None:
    # \x1b[>0q is a private-mode CSI (real claude output); \x1b]0;title\x07 is an OSC.
    assert strip_ansi("a\x1b[>0qb\x1b]0;title\x07c") == "abc"
