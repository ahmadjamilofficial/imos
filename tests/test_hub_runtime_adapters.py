from __future__ import annotations

import asyncio
import os
import sys
from types import SimpleNamespace

from imos.hub import _field_env_key, runtime_adapter_configs
from imos.registry import AdapterRegistry


def test_hub_connections_resolve_to_runtime_gmail_and_github_adapters(monkeypatch):
    connections = [
        {
            "id": "gmail-connection-1",
            "provider": "gmail",
            "name": "Primary Gmail",
            "values": {"email": "user@example.test", "smtp_server": "smtp.gmail.com"},
        },
        {
            "id": "github-connection-1",
            "provider": "github",
            "name": "GitHub",
            "values": {"repo": "owner/repo"},
        },
    ]
    monkeypatch.setattr(
        "imos.hub._config_root",
        lambda: {"automation": {"connections": connections}},
    )
    monkeypatch.setattr(
        "imos.hub._read_env",
        lambda: {
            _field_env_key("gmail", {"key": "app_password"}): "gmail-app-password",
            _field_env_key("github", {"key": "token"}): "github-personal-token",
        },
    )
    monkeypatch.setattr(
        "imos.hub._read_secret",
        lambda provider, field, env: env.get(_field_env_key(provider, field), ""),
    )

    configs = runtime_adapter_configs()
    by_provider = {item["provider"]: item for item in configs}

    assert set(by_provider) == {"email", "github"}
    assert by_provider["email"]["adapter_type"] == "messaging"
    assert by_provider["email"]["config"]["EMAIL_ADDRESS"] == "user@example.test"
    assert by_provider["email"]["config"]["EMAIL_PASSWORD"] == "gmail-app-password"
    assert by_provider["github"]["adapter_type"] == "vcs"
    assert by_provider["github"]["config"]["GITHUB_TOKEN"] == "github-personal-token"


def test_registry_flattens_hub_adapter_config_before_instantiation(monkeypatch):
    monkeypatch.setattr("imos.registry.get_adapter_config", lambda name: {})
    entry = {
        "name": "gmail",
        "adapter_type": "messaging",
        "provider": "email",
        "module": "imos.adapters.messaging.email_adapter",
        "class_name": "EmailAdapter",
        "config": {
            "EMAIL_ADDRESS": "user@example.test",
            "EMAIL_PASSWORD": "app-password",
            "EMAIL_SMTP_SERVER": "smtp.gmail.com",
        },
    }

    adapter = asyncio.run(AdapterRegistry()._instantiate_adapter(entry))

    assert adapter is not None
    assert adapter.address == "user@example.test"
    assert adapter.password == "app-password"
    assert adapter.smtp_server == "smtp.gmail.com"


def test_connector_secrets_prefer_os_keyring_and_are_removed_on_delete(tmp_path, monkeypatch):
    secrets = {}

    def get_password(service, username):
        return secrets.get((service, username))

    def set_password(service, username, password):
        secrets[(service, username)] = password

    def delete_password(service, username):
        secrets.pop((service, username), None)

    fake_keyring = SimpleNamespace(
        get_password=get_password,
        set_password=set_password,
        delete_password=delete_password,
    )
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)
    monkeypatch.setattr("imos.hub.ENV_PATH", tmp_path / ".env")
    field = {"key": "token"}

    from imos.hub import _delete_secret, _read_secret, _write_secret

    _write_secret("github", field, "least-privilege-token")
    assert secrets[("imos.connections", _field_env_key("github", field))] == "least-privilege-token"
    assert not (tmp_path / ".env").exists()
    assert _read_secret("github", field, {}) == "least-privilege-token"

    _delete_secret("github", field)
    assert _read_secret("github", field, {}) == ""


def test_connector_secret_falls_back_to_private_env_file_without_keyring(tmp_path, monkeypatch):
    def unavailable(*args, **kwargs):
        raise RuntimeError("OS keyring unavailable")

    monkeypatch.setitem(
        sys.modules,
        "keyring",
        SimpleNamespace(get_password=unavailable, set_password=unavailable, delete_password=unavailable),
    )
    monkeypatch.setattr("imos.hub.ENV_PATH", tmp_path / ".env")

    from imos.hub import _read_env, _read_secret, _write_secret

    field = {"key": "app_password"}
    _write_secret("gmail", field, "fallback-secret")
    env_path = tmp_path / ".env"

    assert _read_secret("gmail", field, _read_env()) == "fallback-secret"
    if os.name != "nt":
        assert env_path.stat().st_mode & 0o077 == 0


def test_voice_settings_default_to_elevenlabs_and_persist_dynamic_voice(monkeypatch):
    saved = {}
    monkeypatch.setattr(
        "imos.hub._config_root",
        lambda: {"automation": {"voice": {}}},
    )
    monkeypatch.setattr("imos.hub.save_config", lambda config: saved.update(config))

    from imos.hub import get_voice_settings, save_voice_settings

    defaults = get_voice_settings()
    assert defaults["provider"] == "elevenlabs"
    assert defaults["model"] == "eleven_multilingual_v2"
    assert defaults["voice"] == "21m00Tcm4TlvDq8ikWAM"

    settings = save_voice_settings(
        enabled=True,
        voice="custom-elevenlabs-voice",
        rate=175,
        provider="elevenlabs",
        model="eleven_turbo_v2_5",
    )
    assert settings["provider"] == "elevenlabs"
    assert settings["voice"] == "custom-elevenlabs-voice"
    assert settings["model"] == "eleven_turbo_v2_5"
    assert saved["automation"]["voice"]["voice"] == "custom-elevenlabs-voice"
