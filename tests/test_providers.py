from pathlib import Path

from depot.config import Profile
from depot.providers import ProviderAdapter, ProviderRegistry, default_provider_registry


def test_missing_bare_command_falls_back_to_native_application(tmp_path: Path) -> None:
    bundled = tmp_path / "ChatGPT.app" / "Contents" / "Resources" / "codex"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("#!/bin/sh\n")
    bundled.chmod(0o755)
    registry = ProviderRegistry(
        adapters=(
            ProviderAdapter(
                name="codex",
                command_names=("codex",),
                application_paths=(bundled,),
                launch_template="{executable}",
            ),
        ),
        which=lambda _: None,
    )
    profile = Profile(name="codex", launch="codex", seed_via="send_keys")

    resolution = registry.resolve(profile)

    assert resolution.available is True
    assert resolution.executable == bundled
    assert resolution.launch == str(bundled)
    assert resolution.source == "application"


def test_explicit_custom_launch_remains_authoritative(tmp_path: Path) -> None:
    wrapper = tmp_path / "custom-agent"
    wrapper.write_text("#!/bin/sh\n")
    wrapper.chmod(0o755)
    registry = ProviderRegistry(
        adapters=(
            ProviderAdapter(
                name="codex",
                command_names=("codex",),
                application_paths=(),
                launch_template="{executable}",
            ),
        ),
        which=lambda command: "/usr/local/bin/codex" if command == "codex" else None,
    )
    launch = f"{wrapper} --model local {{prompt}}"
    profile = Profile(name="local-codex", provider="codex", launch=launch)

    resolution = registry.resolve(profile)

    assert resolution.available is True
    assert resolution.executable == wrapper
    assert resolution.launch == launch
    assert resolution.source == "explicit"


def test_default_registry_discovers_bundled_codex(tmp_path: Path) -> None:
    bundled = tmp_path / "ChatGPT.app" / "Contents" / "Resources" / "codex"
    bundled.parent.mkdir(parents=True)
    bundled.write_text("#!/bin/sh\n")
    bundled.chmod(0o755)
    registry = default_provider_registry(applications_dir=tmp_path, which=lambda _: None)
    profile = Profile(name="codex", launch="auto", seed_via="send_keys")

    resolution = registry.resolve(profile)

    assert resolution.available is True
    assert resolution.executable == bundled
    assert resolution.launch == str(bundled)
    assert resolution.source == "application"


def test_generic_profile_resolves_explicit_bare_command() -> None:
    registry = ProviderRegistry(adapters=(), which=lambda command: "/bin/zsh")
    profile = Profile(name="shell", launch="zsh", agent=False)

    resolution = registry.resolve(profile)

    assert resolution.available is True
    assert resolution.executable == Path("/bin/zsh")
    assert resolution.launch == "zsh"
    assert resolution.source == "explicit"


def test_adapter_discovery_preserves_configured_arguments(tmp_path: Path) -> None:
    bundled = tmp_path / "codex"
    bundled.write_text("#!/bin/sh\n")
    bundled.chmod(0o755)
    registry = ProviderRegistry(
        adapters=(
            ProviderAdapter(
                name="codex",
                command_names=("codex",),
                application_paths=(bundled,),
                launch_template="{executable}",
            ),
        ),
        which=lambda _: None,
    )
    profile = Profile(
        name="local-codex",
        provider="codex",
        launch="codex --model local",
        seed_via="send_keys",
    )

    resolution = registry.resolve(profile)

    assert resolution.available is True
    assert resolution.launch == f"{bundled} --model local"
