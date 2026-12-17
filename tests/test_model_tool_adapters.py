from __future__ import annotations

from types import SimpleNamespace

import pytest

from imos.adapters.models.anthropic_adapter import AnthropicAdapter
from imos.adapters.models.groq_adapter import GroqAdapter
from imos.adapters.models.openai_adapter import OpenAIAdapter
from imos.adapters.models.openai_compatible_adapter import OpenAICompatibleAdapter
from imos.models import IMOSTask


def _task() -> IMOSTask:
    return IMOSTask(
        task_id="provider-tool-test",
        prompt="Read a harmless project file.",
        subtask_type="agent_turn",
        target_adapter="model",
        metadata={"tools": [{"type": "function", "function": {"name": "imos_read_file", "parameters": {"type": "object"}}}]},
    )


@pytest.mark.parametrize("adapter_type", [OpenAIAdapter, GroqAdapter])
def test_openai_protocol_adapters_normalize_tool_calls(adapter_type, monkeypatch) -> None:
    message = SimpleNamespace(
        content="",
        tool_calls=[SimpleNamespace(
            id="call-1",
            function=SimpleNamespace(name="imos_read_file", arguments='{"path":"README.md"}'),
        )],
    )
    response = SimpleNamespace(
        usage=SimpleNamespace(prompt_tokens=12, completion_tokens=3, total_tokens=15),
        choices=[SimpleNamespace(message=message)],
    )
    adapter = adapter_type(config={"api_key": "test-key"})
    adapter.client = SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=lambda **kwargs: None))
    )

    async def fake_retry(_func, *args, **kwargs):
        return response

    monkeypatch.setattr(adapter, "_retry", fake_retry)
    result = __import__("asyncio").run(adapter._perform_request(_task(), stream=False, callback=None))

    assert result["metadata"]["tool_calls"] == [{
        "id": "call-1",
        "name": "imos_read_file",
        "arguments": '{"path":"README.md"}',
    }]


def test_anthropic_adapter_normalizes_tool_use_blocks(monkeypatch) -> None:
    response = SimpleNamespace(
        usage=SimpleNamespace(input_tokens=11, output_tokens=4),
        content=[
            SimpleNamespace(type="text", text="I will inspect the file."),
            SimpleNamespace(type="tool_use", id="tool-1", name="imos_read_file", input={"path": "README.md"}),
        ],
    )
    adapter = AnthropicAdapter(config={"api_key": "test-key"})
    adapter.client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: None))

    async def fake_retry(_func, *args, **kwargs):
        return response

    monkeypatch.setattr(adapter, "_retry", fake_retry)
    result = __import__("asyncio").run(adapter._perform_request(_task(), stream=False, callback=None))

    assert result["output"] == "I will inspect the file."
    assert result["metadata"]["tool_calls"] == [{
        "id": "tool-1",
        "name": "imos_read_file",
        "arguments": {"path": "README.md"},
    }]


def test_openai_compatible_adapter_preserves_normalized_tool_calls(monkeypatch) -> None:
    adapter = OpenAICompatibleAdapter(config={"model": "local-model"})
    expected = [{
        "id": "compatible-call",
        "name": "imos_read_file",
        "arguments": '{"path":"README.md"}',
    }]

    async def fake_chat(_payload):
        return {"output": "", "metadata": {"tool_calls": expected}}

    async def fake_retry(_func, *args, **kwargs):
        return await args[0](*args[1:], **kwargs)

    monkeypatch.setattr(adapter, "_chat", fake_chat)
    monkeypatch.setattr(adapter, "_retry", fake_retry)
    result = __import__("asyncio").run(adapter._perform_request(_task(), stream=False, callback=None))

    assert result["metadata"]["tool_calls"] == expected
