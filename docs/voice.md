# IMOS dynamic voice

IMOS dashboard speech output uses ElevenLabs-generated audio. It does not use the browser's generic `speechSynthesis` voices.

## Configure ElevenLabs

1. Create an API key in your ElevenLabs account.
2. Open the IMOS dashboard and select **Voice**.
3. Paste the key into **ElevenLabs API key** and select **Save API key**.
4. Select **Refresh voices**, choose one of the voices returned by your account, and select a speech model.
5. Select **Save**, then use **Speak Response** or enable automatic speech for completed chat responses.

The API key is sent only to the local IMOS server. The server stores it through the operating-system keyring when available; if the keyring backend is unavailable, IMOS uses its private local `.env` fallback. The key is never returned by the status or voice-list endpoints and is never sent to browser JavaScript after saving.

## Speech models

- `eleven_multilingual_v2`: expressive multilingual generation.
- `eleven_turbo_v2_5`: lower-latency generation.

IMOS requests MP3 audio from ElevenLabs' streaming text-to-speech endpoint and streams the provider response from the Flask server to the dashboard. The browser plays the generated audio with native audio controls available if autoplay is blocked. The selected voice is discovered dynamically from the authenticated ElevenLabs account; the default voice ID is used only until the user selects an account voice.

## API

- `GET /api/voice/status`: provider readiness and selected voice metadata; never returns the API key.
- `GET /api/voice/voices`: dynamically lists the account's available voices.
- `POST /api/voice/credentials`: stores an API key server-side. JSON body: `{"api_key":"..."}`.
- `DELETE /api/voice/credentials`: removes the saved API key.
- `POST /api/voice/config`: persists enabled state, voice ID and supported speech model.
- `POST /api/voice/synthesize`: accepts `{"text":"..."}` and returns generated `audio/mpeg`.

Speech input is separate from speech output. The dashboard uses the browser's SpeechRecognition implementation when available and retains the optional server-microphone Listen Once route for supported local installations. Microphone access is activated only after the user clicks the microphone control; continuous wake-word listening is not started automatically. Browser speech recognition availability and microphone permission depend on the browser and operating system.

## Limits and safety

- Text synthesis is limited to 5,000 characters per request.
- API keys remain server-side and are not included in task logs or voice status responses.
- Generated audio is not cached by IMOS; responses use `Cache-Control: no-store`.
- Stop cancels the browser's active request or audio playback. Starting a new chat turn or activating the microphone also interrupts current speech output. Provider generation already accepted upstream may continue briefly until the connection is closed.
- Voice generation consumes the quota and credits associated with the configured ElevenLabs account. Check the provider's current pricing and account limits.
- Do not clone or use another person's voice without their permission. Keep generated speech clearly attributable to the configured voice.

## Troubleshooting

- **Key required:** save an ElevenLabs API key in Voice settings.
- **No voices listed:** verify the key and account access, then refresh voices.
- **Generation failed:** check account quota, the selected voice ID, network access and provider status.
- **No playback:** allow audio playback in the browser and check the device's output volume.
- **Microphone unavailable:** grant microphone permission to the dashboard origin or use the Listen Once control on a machine with a supported microphone.

Official API references: [Text to Speech](https://elevenlabs.io/docs/api-reference/text-to-speech/stream) and [Get Voices](https://elevenlabs.io/docs/api-reference/voices/get).
