from __future__ import annotations

import pytest

from imos.model_providers import PROVIDER_PRESETS, add_model_connection


def test_provider_catalog_includes_cloud_local_and_custom() -> None:
    assert {"openai", "anthropic", "groq", "gemini", "ollama", "lmstudio", "vllm", "custom"} <= set(PROVIDER_PRESETS)


def test_custom_provider_requires_endpoint() -> None:
    with pytest.raises(ValueError, match="base URL"):
        add_model_connection("my-server", "custom", "model-id")


def test_add_model_connection_does_not_persist_api_key(monkeypatch) -> None:
    saved = {}
    monkeypatch.setattr("imos.model_providers.save_adapter_config", lambda name, config: saved.update(config))
    monkeypatch.setattr("imos.model_providers.store_model_secret", lambda name, secret: "IMOS_MODEL_MY_MODEL_API_KEY")
    result = add_model_connection("my model", "custom", "model-id", "http://localhost:8000/v1", "secret-value")
    assert "secret-value" not in repr(saved)
    assert "api_key" not in saved
    assert saved["api_key_env"] == "IMOS_MODEL_MY_MODEL_API_KEY"
    assert result["provider"] == "openai_compatible"


def test_add_local_provider_does_not_require_api_key(monkeypatch) -> None:
    saved = {}
    monkeypatch.setattr("imos.model_providers.save_adapter_config", lambda name, config: saved.update(config))
    result = add_model_connection("ollama_local", "ollama", "qwen2.5", "http://localhost:11434/v1")
    assert result["model"] == "qwen2.5"
    assert saved["provider"] == "openai_compatible"

def test_model_manager_persists_secret_only_in_keyring(monkeypatch, tmp_path) -> None:
    import json
    import sys
    from types import SimpleNamespace
    from core import model_manager

    stored = {}
    fake_keyring = SimpleNamespace(
        set_password=lambda service, username, password: stored.update({(service, username): password}),
        get_password=lambda service, username: stored.get((service, username)),
    )
    monkeypatch.setitem(sys.modules, "keyring", fake_keyring)
    monkeypatch.setattr(model_manager, "CONFIG_PATH", tmp_path / "providers.json")
    monkeypatch.setattr(model_manager, "_ensure_dir", lambda: None)

    model_manager.save_providers([{
        "id": "primary",
        "name": "Primary",
        "type": "openai",
        "model": "gpt-4o",
        "api_key": "secret-do-not-write",
        "enabled": True,
        "is_default": True,
    }])

    persisted = json.loads((tmp_path / "providers.json").read_text(encoding="utf-8"))
    assert "secret-do-not-write" not in repr(persisted)
    assert persisted[0]["api_key"] == ""
    loaded = model_manager.load_providers()
    assert loaded[0]["api_key"] == "secret-do-not-write"

def test_generic_provider_adapter_uses_agent_loop_protocol() -> None:
    from imos.adapters.models.generic_model_adapter import GenericModelAdapter

    adapter = GenericModelAdapter(config={
        "provider_label": "OpenRouter",
        "model": "openai/gpt-4o-mini",
        "base_url": "https://openrouter.ai/api/v1",
    })
    assert adapter.provider_name == "openai_compatible"


def test_model_provider_rejects_secret_as_environment_variable_name() -> None:
    with pytest.raises(ValueError, match="environment-variable names"):
        add_model_connection(
            "bad",
            "openai",
            "gpt-4o",
            api_key_env="sk-proj-this-is-a-secret-value-not-an-env-var",
        )
