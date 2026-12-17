from __future__ import annotations

import os
import re
from typing import Any

from imos.config import list_configured_adapters, load_connections_config, save_adapter_config

PROVIDER_PRESETS: dict[str, dict[str, str]] = {
    "openai": {"label": "OpenAI", "adapter": "openai", "model": "gpt-4o", "base_url": ""},
    "anthropic": {"label": "Anthropic", "adapter": "anthropic", "model": "claude-sonnet-4-6", "base_url": ""},
    "groq": {"label": "Groq", "adapter": "groq", "model": "llama-3.3-70b-versatile", "base_url": ""},
    "openrouter": {"label": "OpenRouter", "adapter": "openai_compatible", "model": "openai/gpt-4o-mini", "base_url": "https://openrouter.ai/api/v1"},
    "deepseek": {"label": "DeepSeek", "adapter": "openai_compatible", "model": "deepseek-chat", "base_url": "https://api.deepseek.com/v1"},
    "mistral": {"label": "Mistral", "adapter": "openai_compatible", "model": "mistral-large-latest", "base_url": "https://api.mistral.ai/v1"},
    "together": {"label": "Together AI", "adapter": "openai_compatible", "model": "meta-llama/Meta-Llama-3.1-70B-Instruct-Turbo", "base_url": "https://api.together.xyz/v1"},
    "fireworks": {"label": "Fireworks AI", "adapter": "openai_compatible", "model": "accounts/fireworks/models/llama-v3p1-70b-instruct", "base_url": "https://api.fireworks.ai/inference/v1"},
    "gemini": {"label": "Google Gemini (OpenAI-compatible)", "adapter": "openai_compatible", "model": "gemini-2.0-flash", "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/"},
    "ollama": {"label": "Ollama (local)", "adapter": "openai_compatible", "model": "llama3.1", "base_url": "http://localhost:11434/v1"},
    "lmstudio": {"label": "LM Studio (local)", "adapter": "openai_compatible", "model": "local-model", "base_url": "http://localhost:1234/v1"},
    "vllm": {"label": "vLLM / self-hosted", "adapter": "openai_compatible", "model": "your-model", "base_url": "http://localhost:8000/v1"},
    "custom": {"label": "Custom OpenAI-compatible server", "adapter": "openai_compatible", "model": "", "base_url": ""},
}


def _secret_name(name: str) -> str:
    slug = re.sub(r"[^A-Za-z0-9]+", "_", name).strip("_").upper() or "MODEL"
    return f"IMOS_MODEL_{slug}_API_KEY"


def store_model_secret(name: str, secret: str) -> str:
    """Store a model credential in the OS keychain; return its environment fallback name."""
    env_name = _secret_name(name)
    if not secret:
        return env_name
    try:
        import keyring
        keyring.set_password("imos.model", name, secret)
        return env_name
    except Exception as exc:
        raise RuntimeError(
            "Could not access the operating-system credential store. "
            f"Set {env_name} in your environment and rerun model setup without entering a key."
        ) from exc


def resolve_model_secret(config: dict[str, Any]) -> str:
    env_name = str(config.get("api_key_env") or "").strip()
    if env_name:
        value = os.environ.get(env_name, "").strip()
        if value:
            return value
    key_name = str(config.get("keyring_name") or config.get("name") or "").strip()
    if key_name:
        try:
            import keyring
            return keyring.get_password("imos.model", key_name) or ""
        except Exception:
            return ""
    return ""


def add_model_connection(
    name: str,
    provider: str,
    model: str,
    base_url: str = "",
    api_key: str = "",
    api_key_env: str = "",
    set_default: bool = False,
) -> dict[str, Any]:
    provider_id = provider.strip().lower()
    if provider_id not in PROVIDER_PRESETS:
        provider_id = "custom"
    preset = PROVIDER_PRESETS[provider_id]
    adapter = preset["adapter"]
    if not model.strip():
        raise ValueError("A model ID is required.")
    endpoint = base_url.strip() or preset["base_url"]
    if adapter == "openai_compatible" and not endpoint:
        raise ValueError("A base URL is required for this OpenAI-compatible provider.")
    env_name = (api_key_env.strip().upper() if api_key_env.strip() else _secret_name(name))
    if not re.fullmatch(r"[A-Z_][A-Z0-9_]{0,127}", env_name):
        raise ValueError("API key references must be environment-variable names, not secret values.")
    if api_key:
        store_model_secret(name, api_key)
    config: dict[str, Any] = {
        "name": name,
        "adapter_type": "model",
        "provider": adapter,
        "model": model.strip(),
        "base_url": endpoint,
        "api_key_env": env_name,
        "keyring_name": name,
        "provider_label": preset["label"],
        "auto_connect": True,
    }
    if provider_id in {"ollama", "lmstudio", "vllm"} and not api_key:
        config["api_key"] = "local"
    if not api_key and not api_key_env and provider_id not in {"ollama", "lmstudio", "vllm"}:
        config["credential_missing"] = True
    save_adapter_config(name, config)
    if set_default:
        from imos.config import load_connections_config, save_settings
        settings = load_connections_config().get("settings", {})
        settings["default_model"] = name
        settings["result_synthesis_model"] = name
        save_settings(settings)
    return {key: value for key, value in config.items() if key not in {"api_key", "keyring_name"}}


def model_connection_status() -> list[dict[str, Any]]:
    rows = []
    try:
        default_name = load_connections_config().get("settings", {}).get("default_model")
    except Exception:
        default_name = None
    for item in list_configured_adapters():
        if item.get("adapter_type") != "model":
            continue
        env_name = str(item.get("api_key_env") or "")
        has_secret = bool(os.environ.get(env_name, "")) if env_name else False
        if not has_secret and item.get("keyring_name"):
            try:
                import keyring
                has_secret = bool(keyring.get_password("imos.model", str(item["keyring_name"])))
            except Exception:
                pass
        rows.append({
            "name": item.get("name"),
            "provider": item.get("provider_label") or item.get("provider"),
            "model": item.get("model"),
            "base_url": item.get("base_url") or None,
            "api_key_env": env_name or None,
            "credential_configured": has_secret or item.get("provider") == "openai_compatible" and item.get("api_key") == "local",
            "default": item.get("name") == default_name,
        })
    return rows
