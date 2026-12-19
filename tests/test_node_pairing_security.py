from __future__ import annotations

import json
from pathlib import Path

import pytest

import gateway_runtime.node_pairing as pairing_module
from gateway_runtime.node_pairing import NodePairingStore


def test_pairing_credentials_are_hashed_and_single_use(tmp_path: Path):
    state_path = tmp_path / "nodes.json"
    store = NodePairingStore(state_path)
    pairing = store.create_pairing("my phone")

    raw_state = state_path.read_text(encoding="utf-8")
    assert pairing["pair_code"] not in raw_state
    assert pairing["pair_secret"] not in raw_state
    assert "pair_code_hash" in raw_state
    assert "pair_secret_hash" in raw_state

    node = store.register_node(pairing["pair_code"], pairing["pair_secret"], "Phone", "mobile")
    assert node["node_token"]
    assert node["node_token_hash"] is None
    assert store.authenticate_node(node["node_id"], node["node_token"]) is True
    assert store.authenticate_node(node["node_id"], "wrong-token") is False

    stored = json.loads(state_path.read_text(encoding="utf-8"))
    assert node["node_token"] not in state_path.read_text(encoding="utf-8")
    assert stored["nodes"][0]["node_token_hash"]
    assert store.list_nodes()[0].get("node_token_hash") is None

    with pytest.raises(PermissionError):
        store.register_node(pairing["pair_code"], pairing["pair_secret"], "Second", "mobile")


def test_node_updates_require_bearer_token(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json")
    pairing = store.create_pairing()
    node = store.register_node(pairing["pair_code"], pairing["pair_secret"], "Phone", "mobile")

    with pytest.raises(PermissionError, match="bearer token"):
        store.update_screen(node["node_id"], "screen data")
    with pytest.raises(PermissionError, match="bearer token"):
        store.update_camera(node["node_id"], "camera data")
    with pytest.raises(PermissionError, match="bearer token"):
        store.update_location(node["node_id"], {"lat": 1.0})

    store.update_screen(node["node_id"], "screen data", node["node_token"])
    store.update_camera(node["node_id"], "camera data", node["node_token"])
    store.update_location(node["node_id"], {"lat": 1.0, "lng": 2.0}, node["node_token"])
    assert store.screen(node["node_id"]) == "screen data"
    assert store.camera(node["node_id"]) == "camera data"
    assert store.location(node["node_id"]) == {"lat": 1.0, "lng": 2.0}


def test_pairing_expires_and_bad_secret_attempts_are_limited(tmp_path: Path, monkeypatch):
    now = {"value": 1000.0}
    monkeypatch.setattr(pairing_module.time, "time", lambda: now["value"])
    store = NodePairingStore(tmp_path / "nodes.json", pairing_ttl_seconds=60, max_pair_attempts=3)
    pairing = store.create_pairing()
    now["value"] = 2000.0

    with pytest.raises(PermissionError, match="invalid or expired"):
        store.register_node(pairing["pair_code"], pairing["pair_secret"], "Phone", "mobile")
    assert store.load()["pending_pairs"] == []

    now["value"] = 3000.0
    pairing = store.create_pairing()
    for _ in range(3):
        with pytest.raises(PermissionError):
            store.register_node(pairing["pair_code"], "wrong-secret", "Phone", "mobile")
    assert store.load()["pending_pairs"] == []
    with pytest.raises(PermissionError):
        store.register_node(pairing["pair_code"], pairing["pair_secret"], "Phone", "mobile")


def test_node_token_rotation_and_revocation(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json")
    pairing = store.create_pairing()
    node = store.register_node(pairing["pair_code"], pairing["pair_secret"], "Phone", "mobile")

    new_token = store.rotate_node_token(node["node_id"], node["node_token"])
    assert store.authenticate_node(node["node_id"], node["node_token"]) is False
    assert store.authenticate_node(node["node_id"], new_token) is True
    assert store.revoke_node(node["node_id"]) is True
    assert store.authenticate_node(node["node_id"], new_token) is False


def test_legacy_plaintext_pending_pairs_are_discarded(tmp_path: Path):
    state_path = tmp_path / "nodes.json"
    state_path.write_text(
        json.dumps({
            "pending_pairs": [{"pair_code": "12345678", "pair_secret": "legacy-secret"}],
            "nodes": [],
        }),
        encoding="utf-8",
    )
    store = NodePairingStore(state_path)

    assert store.load()["pending_pairs"] == []


def test_node_payload_sizes_are_bounded(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json")
    pairing = store.create_pairing()
    node = store.register_node(pairing["pair_code"], pairing["pair_secret"], "Phone", "mobile")

    with pytest.raises(ValueError, match="5 MiB"):
        store.update_screen(node["node_id"], "x" * (5 * 1024 * 1024 + 1), node["node_token"])
    with pytest.raises(ValueError, match="16 KiB"):
        store.update_location(node["node_id"], {"data": "x" * (17 * 1024)}, node["node_token"])


def test_pairing_limit_is_enforced_without_evicting_existing_code(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json", max_pending_pairs=1)
    first = store.create_pairing("first")
    with pytest.raises(RuntimeError, match="too many pending"):
        store.create_pairing("second")
    pending = store.load()["pending_pairs"]
    assert len(pending) == 1
    assert pending[0]["pair_code_hash"] == store._hash(first["pair_code"])


def test_legacy_pair_ttl_constructor_alias_remains_supported(tmp_path: Path, monkeypatch):
    now = [1000.0]
    monkeypatch.setattr(pairing_module.time, "time", lambda: now[0])
    store = NodePairingStore(tmp_path / "nodes.json", pair_ttl_seconds=30)
    pairing = store.create_pairing("legacy-config")
    assert float(pairing["expires_at"]) == 1030.0
