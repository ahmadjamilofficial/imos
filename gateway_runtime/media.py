from __future__ import annotations

import asyncio
import base64
import mimetypes
import os
import uuid
import wave
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Optional

import requests


class OpenAIMediaBackend:
    """Workspace-scoped OpenAI image, vision, and realtime speech operations."""

    IMAGE_MODEL_DEFAULT = "gpt-image-2.5-flare"
    VISION_MODEL_DEFAULT = "gpt-4.1-mini"
    TTS_MODEL_DEFAULT = "gpt-realtime-2.1-mini"
    MAX_IMAGE_BYTES = 25 * 1024 * 1024

    def __init__(
        self,
        workspace_root: Path,
        api_key_resolver: Optional[Callable[[], str]] = None,
        http_session: Any = None,
        realtime_client_factory: Optional[Callable[..., Any]] = None,
    ):
        self.workspace_root = Path(workspace_root).resolve()
        self.output_root = self.workspace_root / "artifacts" / "media"
        self.api_key_resolver = api_key_resolver or self._resolve_openai_key
        self.http = http_session or requests
        self.realtime_client_factory = realtime_client_factory

    @staticmethod
    def _resolve_openai_key() -> str:
        for name in ("IMOS_OPENAI_API_KEY", "OPENAI_API_KEY"):
            value = os.environ.get(name, "").strip()
            if value:
                return value
        try:
            from imos.config import load_connections_config
            from imos.model_providers import resolve_model_secret

            for connection in load_connections_config().get("connections", []):
                provider = str(connection.get("provider") or "").lower()
                label = str(connection.get("provider_label") or "").lower()
                name = str(connection.get("name") or "").lower()
                if provider == "openai" or label == "openai" or name == "openai":
                    secret = resolve_model_secret(connection)
                    if secret:
                        return secret
        except Exception:
            pass
        raise RuntimeError(
            "OpenAI media credentials are missing. Configure an OpenAI model connection "
            "or set OPENAI_API_KEY / IMOS_OPENAI_API_KEY in the environment."
        )

    def _api_key(self) -> str:
        key = str(self.api_key_resolver() or "").strip()
        if not key:
            raise RuntimeError("OpenAI API key resolver returned an empty credential.")
        return key

    def _output_path(self, category: str, extension: str) -> Path:
        directory = self.output_root / category
        directory.mkdir(parents=True, exist_ok=True)
        return directory / f"{uuid.uuid4().hex}.{extension}"

    def _workspace_file(self, value: str) -> Path:
        candidate = Path(value).expanduser()
        if not candidate.is_absolute():
            candidate = self.workspace_root / candidate
        resolved = candidate.resolve()
        try:
            resolved.relative_to(self.workspace_root)
        except ValueError as exc:
            raise ValueError("media input must be inside the configured workspace") from exc
        if not resolved.is_file():
            raise FileNotFoundError(f"image file not found: {value}")
        return resolved

    def generate_image(self, prompt: str, size: str = "1024x1024") -> dict[str, Any]:
        prompt = str(prompt or "").strip()
        if not prompt:
            raise ValueError("image prompt is required")
        if len(prompt) > 32000:
            raise ValueError("image prompt exceeds the 32,000 character limit")
        if size not in {"1024x1024", "1024x1536", "1536x1024", "auto"}:
            raise ValueError("unsupported image size")
        model = os.environ.get("IMOS_IMAGE_MODEL", self.IMAGE_MODEL_DEFAULT).strip()
        response = self.http.post(
            "https://api.openai.com/v1/images/generations",
            headers={"Authorization": f"Bearer {self._api_key()}", "Content-Type": "application/json"},
            json={"model": model, "prompt": prompt, "n": 1, "size": size},
            timeout=(15, 180),
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data") or []
        if not data or not data[0].get("b64_json"):
            raise RuntimeError("OpenAI image response did not contain base64 image data.")
        image_bytes = base64.b64decode(data[0]["b64_json"], validate=True)
        output_path = self._output_path("images", "png")
        output_path.write_bytes(image_bytes)
        return {"path": str(output_path), "model": model, "format": "png"}

    def analyze_image(self, path: str, prompt: str = "Describe this image.") -> dict[str, Any]:
        image_path = self._workspace_file(path)
        if image_path.stat().st_size > self.MAX_IMAGE_BYTES:
            raise ValueError("image exceeds the 25 MiB analysis limit")
        mime_type, _ = mimetypes.guess_type(image_path.name)
        if mime_type not in {"image/png", "image/jpeg", "image/webp"}:
            raise ValueError("image must be PNG, JPEG, or WEBP")
        image_data = base64.b64encode(image_path.read_bytes()).decode("ascii")
        model = os.environ.get("IMOS_VISION_MODEL", self.VISION_MODEL_DEFAULT).strip()
        response = self.http.post(
            "https://api.openai.com/v1/chat/completions",
            headers={"Authorization": f"Bearer {self._api_key()}", "Content-Type": "application/json"},
            json={
                "model": model,
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": str(prompt or "Describe this image.")[:12000]},
                        {"type": "image_url", "image_url": {"url": f"data:{mime_type};base64,{image_data}"}},
                    ],
                }],
            },
            timeout=(15, 120),
        )
        response.raise_for_status()
        payload = response.json()
        choices = payload.get("choices") or []
        if not choices:
            raise RuntimeError("OpenAI vision response did not contain a completion.")
        content = choices[0].get("message", {}).get("content", "")
        if isinstance(content, list):
            content = "\n".join(str(item.get("text", "")) for item in content if isinstance(item, dict))
        return {"analysis": str(content), "model": model, "source": str(image_path)}

    def _run_async(self, coroutine):
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            return asyncio.run(coroutine)
        # Gateway hosts may already have an event loop. Run the SDK coroutine
        # on a dedicated worker thread rather than nesting asyncio.run().
        with ThreadPoolExecutor(max_workers=1) as executor:
            return executor.submit(asyncio.run, coroutine).result(timeout=120)

    def text_to_speech(self, text: str, voice: str = "marin") -> dict[str, Any]:
        text = str(text or "").strip()
        if not text:
            raise ValueError("text is required for speech generation")
        if len(text) > 12000:
            raise ValueError("speech text exceeds the 12,000 character limit")
        allowed_voices = {"alloy", "ash", "ballad", "coral", "echo", "sage", "shimmer", "verse", "marin", "cedar"}
        if voice not in allowed_voices:
            raise ValueError(f"unsupported realtime voice: {voice}")
        try:
            from openai import AsyncOpenAI
        except ImportError as exc:
            raise RuntimeError("Install the OpenAI Python SDK to enable realtime speech generation.") from exc
        factory = self.realtime_client_factory or AsyncOpenAI
        model = os.environ.get("IMOS_TTS_MODEL", self.TTS_MODEL_DEFAULT).strip()

        async def synthesize():
            audio_chunks = []
            transcript_chunks = []
            completed = False
            async with factory(api_key=self._api_key(), timeout=90) as client:
                async with client.realtime.connect(model=model) as connection:
                    await connection.session.update(session={
                        "type": "realtime",
                        "output_modalities": ["audio"],
                        "audio": {
                            "output": {
                                "format": {"type": "audio/pcm", "rate": 24000},
                                "voice": voice,
                            }
                        },
                    })
                    await connection.conversation.item.create(item={
                        "type": "message",
                        "role": "user",
                        "content": [{"type": "input_text", "text": text}],
                    })
                    await connection.response.create()
                    async for event in connection:
                        if event.type == "response.output_audio.delta":
                            audio_chunks.append(base64.b64decode(event.delta))
                        elif event.type == "response.output_audio_transcript.delta":
                            transcript_chunks.append(event.delta)
                        elif event.type == "response.done":
                            if event.response.status != "completed":
                                raise RuntimeError(f"Realtime speech response ended: {event.response.status}")
                            completed = True
                            break
                        elif event.type == "error":
                            raise RuntimeError(event.error.message)
                    if not completed:
                        raise RuntimeError("Realtime speech connection closed before the response completed.")
                    if not audio_chunks:
                        raise RuntimeError("Realtime speech response contained no audio.")
            return b"".join(audio_chunks), "".join(transcript_chunks)

        pcm_audio, transcript = self._run_async(synthesize())
        output_path = self._output_path("audio", "wav")
        with wave.open(str(output_path), "wb") as audio_file:
            audio_file.setnchannels(1)
            audio_file.setsampwidth(2)
            audio_file.setframerate(24000)
            audio_file.writeframes(pcm_audio)
        return {
            "path": str(output_path),
            "model": model,
            "voice": voice,
            "transcript": transcript,
            "ai_generated_voice_disclosure": "This audio is AI-generated.",
        }
