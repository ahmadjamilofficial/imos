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
