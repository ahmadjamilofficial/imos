from pathlib import Path


def test_dashboard_server_binds_to_loopback_by_default():
    source = (Path(__file__).resolve().parents[1] / "imos_server.py").read_text(encoding="utf-8")
    assert 'app.run(host="127.0.0.1"' in source
    assert 'app.run(host="0.0.0.0"' not in source


def test_voice_credentials_are_stored_through_secret_store_helpers():
    source = (Path(__file__).resolve().parents[1] / "imos_server.py").read_text(encoding="utf-8")
    assert '_write_secret("voice", VOICE_SECRET_FIELD, api_key)' in source
    assert '_delete_secret("voice", VOICE_SECRET_FIELD)' in source
    assert 'jsonify({"ok": True, "configured": bool(ElevenLabsVoice().api_key())})' in source
