from __future__ import annotations

import base64
import wave
from pathlib import Path
from types import SimpleNamespace

import pytest

from gateway_runtime.media import OpenAIMediaBackend


class FakeResponse:
    def __init__(self, payload):
        self.payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self.payload


class FakeHTTP:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def post(self, url, **kwargs):
        self.calls.append((url, kwargs))
        return self.responses.pop(0)


def test_image_generation_saves_openai_base64_response_in_workspace(tmp_path: Path):
    image_bytes = b"test-image-bytes"
    http = FakeHTTP([FakeResponse({"data": [{"b64_json": base64.b64encode(image_bytes).decode()}]})])
    backend = OpenAIMediaBackend(tmp_path, api_key_resolver=lambda: "test-key", http_session=http)

    result = backend.generate_image("A simple test image")

    output = Path(result["path"])
    assert output.is_file()
    assert output.read_bytes() == image_bytes
    assert output.is_relative_to(tmp_path)
    assert result["model"] == "gpt-image-2.5-flare"
    assert http.calls[0][0] == "https://api.openai.com/v1/images/generations"
    assert http.calls[0][1]["headers"]["Authorization"] == "Bearer test-key"


def test_image_analysis_uses_workspace_image_and_returns_vision_text(tmp_path: Path):
    image_path = tmp_path / "input.png"
    image_path.write_bytes(b"fake-png")
    http = FakeHTTP([FakeResponse({"choices": [{"message": {"content": "A test image."}}]})])
    backend = OpenAIMediaBackend(tmp_path, api_key_resolver=lambda: "test-key", http_session=http)

    result = backend.analyze_image("input.png", "What is shown?")

    assert result["analysis"] == "A test image."
    request = http.calls[0][1]["json"]
    image_part = request["messages"][0]["content"][1]
    assert image_part["image_url"]["url"].startswith("data:image/png;base64,")
    assert request["model"] == "gpt-4.1-mini"


def test_image_analysis_rejects_paths_outside_workspace(tmp_path: Path):
    outside = tmp_path.parent / "outside.png"
    outside.write_bytes(b"image")
    backend = OpenAIMediaBackend(tmp_path, api_key_resolver=lambda: "test-key", http_session=FakeHTTP([]))

    with pytest.raises(ValueError, match="inside the configured workspace"):
        backend.analyze_image(str(outside))


class FakeConnection:
    def __init__(self, include_done=True):
        self.include_done = include_done
        self.session = SimpleNamespace(update=self._update_session)
        self.conversation = SimpleNamespace(item=SimpleNamespace(create=self._create_item))
        self.response = SimpleNamespace(create=self._create_response)
        self.session_config = None
        self.item = None

    async def _update_session(self, **kwargs):
        self.session_config = kwargs

    async def _create_item(self, **kwargs):
        self.item = kwargs

    async def _create_response(self):
        return None

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False

    def __aiter__(self):
        async def events():
            yield SimpleNamespace(
                type="response.output_audio.delta",
                delta=base64.b64encode(b"\\x00\\x00" * 8).decode(),
            )
            yield SimpleNamespace(type="response.output_audio_transcript.delta", delta="Hello.")
            if self.include_done:
                yield SimpleNamespace(type="response.done", response=SimpleNamespace(status="completed"))
        return events()


class FakeRealtimeClient:
    def __init__(self, connection):
        self.realtime = SimpleNamespace(connect=lambda **kwargs: connection)

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, tb):
        return False


def test_text_to_speech_uses_realtime_and_saves_wav(tmp_path: Path):
    connection = FakeConnection()
    factory_calls = []

    def factory(**kwargs):
        factory_calls.append(kwargs)
        return FakeRealtimeClient(connection)

    backend = OpenAIMediaBackend(
        tmp_path,
        api_key_resolver=lambda: "test-key",
        realtime_client_factory=factory,
    )
    result = backend.text_to_speech("Hello from IMOS")

    output = Path(result["path"])
    assert output.is_file()
    assert result["transcript"] == "Hello."
    assert result["ai_generated_voice_disclosure"] == "This audio is AI-generated."
    assert factory_calls[0]["api_key"] == "test-key"
    assert connection.session_config["session"]["output_modalities"] == ["audio"]
    with wave.open(str(output), "rb") as audio:
        assert audio.getframerate() == 24000
        assert audio.getnchannels() == 1
        assert audio.getnframes() == 8


def test_text_to_speech_rejects_incomplete_realtime_response(tmp_path: Path):
    connection = FakeConnection(include_done=False)
    backend = OpenAIMediaBackend(
        tmp_path,
        api_key_resolver=lambda: "test-key",
        realtime_client_factory=lambda **kwargs: FakeRealtimeClient(connection),
    )

    with pytest.raises(RuntimeError, match="closed before the response completed"):
        backend.text_to_speech("Hello")


def test_media_backend_requires_an_api_key(tmp_path: Path):
    backend = OpenAIMediaBackend(tmp_path, api_key_resolver=lambda: "")

    with pytest.raises(RuntimeError, match="empty credential"):
        backend.generate_image("A test")
