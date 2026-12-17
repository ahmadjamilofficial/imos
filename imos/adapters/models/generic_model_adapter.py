from __future__ import annotations

from typing import Any

from imos.adapters.models.common import OpenAICompatibleMixin


class GenericModelAdapter(OpenAICompatibleMixin):
    """Adapter for arbitrary OpenAI-compatible hosted or self-hosted inference servers."""

    def __init__(self, name: str = "custom_model", config: dict[str, Any] | None = None) -> None:
        values = dict(config or {})
        provider = str(values.get("provider_label") or values.get("provider") or "openai_compatible")
        super().__init__(name=name, provider_name=provider, config=values, default_model=str(values.get("model") or "local-model"))
        self.base_url = str(values.get("base_url") or "http://localhost:8000/v1").rstrip("/")
        self.api_key = str(values.get("api_key") or values.get("OPENAI_API_KEY") or "")
