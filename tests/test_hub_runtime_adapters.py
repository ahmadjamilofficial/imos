from __future__ import annotations

import asyncio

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
