from __future__ import annotations

from types import SimpleNamespace

import pytest

from imos.elevenlabs_voice import DEFAULT_VOICE_ID, ElevenLabsVoice


class FakeResponse:
    def __init__(self, status_code=200, payload=None, chunks=None):
        self.status_code = status_code
        self._payload = payload or {}
        self._chunks = chunks or []
        self.closed = False

    def json(self):
        return self._payload

    def iter_content(self, chunk_size):
        yield from self._chunks

    def close(self):
        self.closed = True


class FakeSession:
    def __init__(self, get_response=None, post_response=None):
        self.get_response = get_response or FakeResponse(payload={"voices": []})
        self.post_response = post_response or FakeResponse(chunks=[b"audio", b"-bytes"])
        self.calls = []

    def get(self, *args, **kwargs):
        self.calls.append(("get", args, kwargs))
        return self.get_response

    def post(self, *args, **kwargs):
        self.calls.append(("post", args, kwargs))
        return self.post_response


def test_voice_status_never_exposes_api_key(monkeypatch):
    monkeypatch.setattr("imos.elevenlabs_voice._read_secret", lambda *args: "private-secret")
    status = ElevenLabsVoice().status()
    assert status["available"] is True
    assert status["provider"] == "elevenlabs"
    assert status["voice_id"] == DEFAULT_VOICE_ID
    assert "private-secret" not in str(status)


def test_voice_status_reports_missing_key(monkeypatch):
    monkeypatch.setattr("imos.elevenlabs_voice._read_secret", lambda *args: "")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    status = ElevenLabsVoice().status()
    assert status["available"] is False
    assert "API key" in status["error"]


def test_list_voices_returns_only_public_voice_metadata(monkeypatch):
    monkeypatch.setattr("imos.elevenlabs_voice._read_secret", lambda *args: "private-secret")
    session = FakeSession(get_response=FakeResponse(payload={"voices": [
        {"voice_id": "voice-1", "name": "Studio Voice", "category": "professional", "preview_url": "private"},
        {"voice_id": "", "name": "Invalid"},
    ]}))
    voices = ElevenLabsVoice(session=session).list_voices()
    assert voices == [{"voice_id": "voice-1", "name": "Studio Voice", "category": "professional"}]
    assert session.calls[0][2]["headers"]["xi-api-key"] == "private-secret"


def test_speech_stream_uses_provider_generated_mp3_and_closes_response(monkeypatch):
    monkeypatch.setattr("imos.elevenlabs_voice._read_secret", lambda *args: "private-secret")
    upstream = FakeResponse(chunks=[b"mp3-", b"chunk"])
    session = FakeSession(post_response=upstream)
    provider = ElevenLabsVoice(session=session)
    response = provider.open_speech_stream("Hello IMOS", voice_id="voice-1")
    call = session.calls[0]
    assert call[0] == "post"
    assert call[1][0].endswith("/text-to-speech/voice-1/stream")
    assert call[2]["params"]["output_format"] == "mp3_44100_128"
    assert call[2]["json"]["model_id"] == "eleven_multilingual_v2"
    assert b"".join(provider.iter_audio(response)) == b"mp3-chunk"
    assert upstream.closed is True


@pytest.mark.parametrize("text,voice,model", [
    ("", "voice-1", "eleven_multilingual_v2"),
    ("hello", "", "eleven_multilingual_v2"),
    ("hello", "voice/../other", "eleven_multilingual_v2"),
    ("hello", "voice-1", "unsupported-model"),
    ("x" * 5001, "voice-1", "eleven_multilingual_v2"),
])
def test_speech_stream_rejects_invalid_input_before_network(monkeypatch, text, voice, model):
    monkeypatch.setattr("imos.elevenlabs_voice._read_secret", lambda *args: "private-secret")
    session = FakeSession()
    with pytest.raises(ValueError):
        ElevenLabsVoice(session=session).open_speech_stream(text, voice_id=voice, model_id=model)
    assert session.calls == []


def test_speech_stream_requires_configured_secret(monkeypatch):
    monkeypatch.setattr("imos.elevenlabs_voice._read_secret", lambda *args: "")
    monkeypatch.delenv("ELEVENLABS_API_KEY", raising=False)
    with pytest.raises(RuntimeError, match="not configured"):
        ElevenLabsVoice(session=FakeSession()).open_speech_stream("Hello")
