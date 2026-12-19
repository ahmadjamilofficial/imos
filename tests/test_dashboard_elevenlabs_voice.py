from pathlib import Path


def test_dashboard_uses_server_generated_dynamic_voice_not_browser_tts():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")

    assert "/api/voice/synthesize" in html
    assert "/api/voice/voices" in html
    assert "saveElevenLabsKey" in html
    assert "playVoiceText" in html
    assert "voice-auto-speak" in html
    assert "speechSynthesis" not in html
    assert "pyttsx3" not in html


def test_dashboard_voice_control_can_abort_playback_and_synthesis():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")

    assert "voiceSynthesisController.abort()" in html
    assert "voiceAudio.pause()" in html
    assert "URL.revokeObjectURL" in html


def test_voice_output_is_interrupted_when_user_starts_a_new_turn():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")

    assert "if (voiceAudio || voiceSynthesisController) stopVoice();" in html


def test_voice_player_has_native_controls_for_autoplay_restrictions():
    html = (Path(__file__).resolve().parents[1] / "static" / "dashboard.html").read_text(encoding="utf-8")
    assert "voiceAudio.controls = true" in html
    assert "Audio ready — press play in the audio controls." in html
