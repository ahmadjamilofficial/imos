from __future__ import annotations

import os
import re
from typing import Any, Iterator

import requests

from imos.hub import _read_secret


VOICE_SECRET_FIELD = {"key": "api_key", "env_key": "ELEVENLABS_API_KEY"}
DEFAULT_VOICE_ID = "21m00Tcm4TlvDq8ikWAM"
DEFAULT_MODEL_ID = "eleven_multilingual_v2"
API_BASE = "https://api.elevenlabs.io/v1"


class ElevenLabsVoice:
    """Server-side ElevenLabs speech generation; credentials never reach the browser."""

    def __init__(self, *, session: Any = requests, timeout: tuple[int, int] = (10, 90)) -> None:
        self.session = session
        self.timeout = timeout

    def api_key(self) -> str:
        key = _read_secret("voice", VOICE_SECRET_FIELD)
        if not key:
            key = os.environ.get("ELEVENLABS_API_KEY", "").strip()
        return key

    def status(self, voice_id: str = DEFAULT_VOICE_ID) -> dict[str, Any]:
        configured = bool(self.api_key())
        return {
            "provider": "elevenlabs",
            "provider_label": "ElevenLabs",
            "available": configured,
            "voice_id": voice_id or DEFAULT_VOICE_ID,
            "model_id": DEFAULT_MODEL_ID,
            "error": None if configured else "Add an ElevenLabs API key in Voice settings.",
        }

    def list_voices(self) -> list[dict[str, str]]:
        key = self.api_key()
        if not key:
            raise RuntimeError("ElevenLabs API key is not configured.")
        response = self.session.get(
            f"{API_BASE}/voices",
            headers={"xi-api-key": key, "Accept": "application/json"},
            timeout=self.timeout,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"ElevenLabs voice discovery failed (HTTP {response.status_code}).")
        payload = response.json()
        voices = []
        for item in payload.get("voices", []):
            voice_id = str(item.get("voice_id", "")).strip()
            name = str(item.get("name", "")).strip()
            if voice_id and name:
                voices.append({
                    "voice_id": voice_id,
                    "name": name,
                    "category": str(item.get("category", "voice")),
                })
        return voices

    def open_speech_stream(
        self,
        text: str,
        *,
        voice_id: str = DEFAULT_VOICE_ID,
        model_id: str = DEFAULT_MODEL_ID,
    ) -> Any:
        clean_text = str(text or "").strip()
        if not clean_text:
            raise ValueError("Text is required.")
        if len(clean_text) > 5000:
            raise ValueError("Text exceeds the 5,000-character speech limit.")
        selected_voice = str(voice_id or "").strip()
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,128}", selected_voice):
            raise ValueError("A valid ElevenLabs voice ID is required.")
        selected_model = str(model_id or DEFAULT_MODEL_ID).strip()
        if selected_model not in {"eleven_multilingual_v2", "eleven_turbo_v2_5"}:
            raise ValueError("Unsupported ElevenLabs model.")
        key = self.api_key()
        if not key:
            raise RuntimeError("ElevenLabs API key is not configured.")
        response = self.session.post(
            f"{API_BASE}/text-to-speech/{selected_voice}/stream",
            params={"output_format": "mp3_44100_128"},
            headers={
                "xi-api-key": key,
                "Accept": "audio/mpeg",
                "Content-Type": "application/json",
            },
            json={
                "text": clean_text,
                "model_id": selected_model,
                "voice_settings": {
                    "stability": 0.45,
                    "similarity_boost": 0.78,
                    "style": 0.25,
                    "use_speaker_boost": True,
                },
            },
            timeout=self.timeout,
            stream=True,
        )
        if response.status_code >= 400:
            response.close()
            raise RuntimeError(f"ElevenLabs speech generation failed (HTTP {response.status_code}).")
        return response

    @staticmethod
    def iter_audio(response: Any) -> Iterator[bytes]:
        try:
            for chunk in response.iter_content(chunk_size=16_384):
                if chunk:
                    yield chunk
        finally:
            response.close()
