from __future__ import annotations

import json
from pathlib import Path

import pytest

from gateway_runtime.node_pairing import NodePairingStore


def test_pair_secret_is_hashed_at_rest_and_pairing_is_single_use(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json")
    pairing = store.create_pairing("phone")

    persisted = store.path.read_text(encoding="utf-8")
    state = json.loads(persisted)
    pending = state["pending_pairs"][0]

    assert pairing["pair_secret"] not in persisted
    assert "pair_secret_hash" in pending
    assert pending["pair_code"] == pairing["pair_code"]

    node = store.register_node(pairing["pair_code"], pairing["pair_secret"], "My phone", "android")
    assert node["name"] == "My phone"
    assert len(store.list_nodes()) == 1
    assert pairing["pair_secret"] not in store.path.read_text(encoding="utf-8")

    with pytest.raises(KeyError, match="invalid or expired"):
        store.register_node(pairing["pair_code"], pairing["pair_secret"], "Replay", "android")


def test_expired_pairing_is_removed_and_cannot_register(tmp_path: Path, monkeypatch):
    import gateway_runtime.node_pairing as pairing_module

    now = [1000.0]
    monkeypatch.setattr(pairing_module.time, "time", lambda: now[0])
    store = NodePairingStore(tmp_path / "nodes.json", pair_ttl_seconds=30)
    pairing = store.create_pairing("phone")
    now[0] = float(pairing["expires_at"]) + 1

    with pytest.raises(KeyError, match="invalid or expired"):
        store.register_node(pairing["pair_code"], pairing["pair_secret"], "Expired", "android")

    assert store.load()["pending_pairs"] == []
    assert store.list_nodes() == []


def test_old_unbounded_plaintext_pairings_are_not_accepted(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json")
    store.path.write_text(json.dumps({
        "pending_pairs": [{"pair_code": "legacy", "pair_secret": "legacy-secret"}],
        "nodes": [],
    }), encoding="utf-8")

    with pytest.raises(KeyError, match="invalid or expired"):
        store.register_node("legacy", "legacy-secret", "Legacy", "android")

    assert store.load()["pending_pairs"] == []


def test_pending_pairing_limit_is_enforced(tmp_path: Path):
    store = NodePairingStore(tmp_path / "nodes.json", max_pending_pairs=1)
    store.create_pairing("first")

    with pytest.raises(RuntimeError, match="too many pending"):
        store.create_pairing("second")


def test_node_state_file_permissions_are_restricted_on_posix(tmp_path: Path):
    import os

    store = NodePairingStore(tmp_path / "nodes.json")
    store.create_pairing()

    if os.name != "nt":
        assert store.path.stat().st_mode & 0o077 == 0
