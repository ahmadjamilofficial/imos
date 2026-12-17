from __future__ import annotations

from pathlib import Path

import pytest

from gateway_runtime.auth import ClerkAuthManager


def test_complete_login_rejects_unverified_token_without_saving_state(tmp_path: Path, monkeypatch):
    manager = ClerkAuthManager(tmp_path)
    saved = []
    monkeypatch.setattr(manager, "verify_clerk_token", lambda token: (_ for _ in ()).throw(ValueError("invalid JWT")))
    monkeypatch.setattr(manager, "save_state", lambda state: saved.append(state))

    with pytest.raises(ValueError, match="invalid JWT"):
        manager.complete_login("attacker-controlled-token")

    assert saved == []
    assert manager.is_signed_in() is False


def test_complete_login_requires_subject_claim(tmp_path: Path, monkeypatch):
    manager = ClerkAuthManager(tmp_path)
    saved = []
    monkeypatch.setattr(manager, "verify_clerk_token", lambda token: {"sid": "session-1"})
    monkeypatch.setattr(manager, "save_state", lambda state: saved.append(state))

    with pytest.raises(ValueError, match="subject claim"):
        manager.complete_login("verified-token")

    assert saved == []


def test_complete_login_uses_verified_clerk_claims(tmp_path: Path, monkeypatch):
    manager = ClerkAuthManager(tmp_path)
    saved = []
    monkeypatch.setattr(
        manager,
        "verify_clerk_token",
        lambda token: {"sub": "user-1", "sid": "session-1", "email": "user@example.test"},
    )
    monkeypatch.setattr(manager, "save_state", lambda state: saved.append(state))

    state = manager.complete_login("verified-token")

    assert state.signed_in is True
    assert state.user_id == "user-1"
    assert state.local_session_id != "session-1"
    assert state.local_session_hash
    assert state.email == "user@example.test"
    assert saved == [state]


def test_save_state_restricts_local_session_file_permissions(tmp_path: Path):
    manager = ClerkAuthManager(tmp_path)
    manager.save_state(__import__("gateway_runtime.auth", fromlist=["AuthState"]).AuthState(signed_in=True))

    if manager.state_path.exists():
        assert manager.state_path.stat().st_mode & 0o077 == 0


def test_session_token_is_not_persisted_in_plaintext_and_bearer_still_validates(tmp_path: Path):
    manager = ClerkAuthManager(tmp_path)
    from gateway_runtime.auth import AuthState

    manager.save_state(AuthState(signed_in=True, local_session_id="session-1", token="sensitive-jwt"))
    persisted = manager.state_path.read_text(encoding="utf-8")

    assert "session-1" not in persisted
    assert "sensitive-jwt" not in persisted
    assert "token_hash" in persisted
    assert manager.validate_bearer("Bearer sensitive-jwt") is True
    assert manager.validate_bearer("Bearer different-jwt") is False


def test_legacy_plaintext_session_token_is_migrated_to_hash_on_save(tmp_path: Path):
    import json

    manager = ClerkAuthManager(tmp_path)
    manager.state_path.write_text(json.dumps({
        "signed_in": True,
        "local_session_id": "legacy-session",
        "user_id": "legacy-user",
        "token": "legacy-jwt",
    }), encoding="utf-8")

    state = manager.load_state()
    assert state.token == ""
    assert manager.validate_bearer("legacy-jwt") is True

    manager.save_state(state)
    persisted = manager.state_path.read_text(encoding="utf-8")
    assert "legacy-jwt" not in persisted


def test_complete_login_ignores_unverified_callback_email(tmp_path: Path, monkeypatch):
    manager = ClerkAuthManager(tmp_path)
    monkeypatch.setattr(manager, "verify_clerk_token", lambda token: {"sub": "user-1", "sid": "session-1"})

    state = manager.complete_login("verified-token", "attacker-controlled@example.test")

    assert state.email == ""
    assert manager.load_state().email == ""


def test_cli_issued_imos_session_cookie_is_accepted(tmp_path: Path, monkeypatch):
    manager = ClerkAuthManager(tmp_path)
    monkeypatch.setattr(manager, "verify_clerk_token", lambda token: {"sub": "user-1", "sid": "session-1"})
    state = manager.complete_login("verified-token")

    assert state.local_session_id != "session-1"
    assert manager.validate_cookie(f"imos_session={state.local_session_id}") is True
    assert manager.validate_cookie(f"connect_session={state.local_session_id}") is True
    assert manager.validate_cookie("imos_session=session-1") is False


def test_webhook_bearer_is_not_valid_for_interactive_gateway_requests(tmp_path: Path):
    manager = ClerkAuthManager(tmp_path, webhook_bearer_token="webhook-secret")

    assert manager.validate_bearer("Bearer webhook-secret") is True
    assert manager.request_authenticated({"Authorization": "Bearer webhook-secret"}) is False


def test_local_cookie_token_is_hashed_at_rest(tmp_path: Path, monkeypatch):
    import json
    from gateway_runtime.auth import AuthState

    manager = ClerkAuthManager(tmp_path)
    state = AuthState(
        signed_in=True,
        local_session_id="random-local-cookie-token",
        token="clerk-session-jwt",
    )
    manager.save_state(state)
    payload = json.loads(manager.state_path.read_text(encoding="utf-8"))

    assert "local_session_id" not in payload
    assert "random-local-cookie-token" not in json.dumps(payload)
    assert payload["local_session_hash"]
    assert manager.validate_cookie("imos_session=random-local-cookie-token") is True
