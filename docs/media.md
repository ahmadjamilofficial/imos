# Media tools

IMOS currently has working OpenAI-backed image generation, image analysis, and text-to-speech tools.

## Credentials

The media backend looks for credentials in this order:

1. `IMOS_OPENAI_API_KEY`
2. `OPENAI_API_KEY`
3. A configured OpenAI model connection stored through the IMOS model connection manager / OS keychain.

Credentials are never written into media tool arguments or generated artifacts. If the media tools are blocked by the gateway policy, explicitly allow the media group in your gateway configuration:

```json
{
  "tools": {
    "allow": ["group:media"]
  }
}
```

## Image generation

The `image_generate` tool sends a prompt to the OpenAI Images API and saves the returned PNG under `artifacts/media/images/`. The default model is `gpt-image-2.5-flare`; set `IMOS_IMAGE_MODEL` to select another supported model. Supported size values are `1024x1024`, `1024x1536`, `1536x1024`, and `auto`.

## Image analysis

The `image_analyze` tool accepts an image path inside the configured workspace. It rejects paths outside the workspace, files larger than 25 MiB, and unsupported formats. PNG, JPEG, and WEBP are supported. The default vision model is `gpt-4.1-mini`; set `IMOS_VISION_MODEL` to select another compatible vision model.

## Text to speech

The `tts` tool uses the OpenAI Realtime API and saves mono 24 kHz PCM audio in a WAV container under `artifacts/media/audio/`. The default model is `gpt-realtime-2.1-mini`; set `IMOS_TTS_MODEL` to select another compatible Realtime model. The returned result includes the transcript and an explicit disclosure that the voice is AI-generated.

The previous `/v1/audio/speech` models `tts-1`, `tts-1-hd`, and `gpt-4o-mini-tts` are scheduled to shut down on 2027-01-06, so IMOS uses the Realtime API for new speech generation instead of building on that soon-to-be-retired endpoint.

## Music and video

`music_generate` and `video_generate` remain unavailable until a provider with a documented API endpoint and credentials is configured. IMOS returns an explicit not-configured result rather than pretending those jobs ran.

## Official API references

- [OpenAI image generation API](https://developers.openai.com/api/reference/resources/images/methods/generate)
- [OpenAI images and vision guide](https://developers.openai.com/api/docs/guides/images-vision)
- [OpenAI Realtime API connection guide](https://developers.openai.com/api/reference/python/resources/realtime/methods/connect)
- [OpenAI Realtime server events](https://developers.openai.com/api/reference/resources/realtime/server-events)
- [OpenAI text-to-speech migration notice](https://developers.openai.com/api/docs/guides/text-to-speech)
