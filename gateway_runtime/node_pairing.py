from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
from functools import wraps
import time
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Tuple


def _serialized(method):
    @wraps(method)
    def wrapped(self, *args, **kwargs):
        with self._lock:
            return method(self, *args, **kwargs)
    return wrapped


@dataclass
class NodePairingStore:
    path: Path
    pair_ttl_seconds: int = 300
    max_pending_pairs: int = 10

    def __post_init__(self):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()

    def _default(self) -> Dict[str, Any]:
        return {"pending_pairs": [], "nodes": []}

    @staticmethod
    def _secret_digest(secret: str) -> str:
        return hashlib.sha256(str(secret).encode("utf-8")).hexdigest()

    def load(self) -> Dict[str, Any]:
        if not self.path.exists():
            return self._default()
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if isinstance(data, dict):
                merged = self._default()
                merged.update(data)
                return merged
        except (OSError, json.JSONDecodeError):
            pass
        return self._default()

    @_serialized
    def save(self, state: Dict[str, Any]):
        # Node state can contain screen, camera, and location data. Write
        # atomically and restrict the file to the current OS user where possible.
        temporary = self.path.with_name(self.path.name + ".tmp")
        temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
        try:
            os.chmod(temporary, 0o600)
        except OSError:
            pass
        os.replace(temporary, self.path)
        try:
            os.chmod(self.path, 0o600)
        except OSError:
            pass

    def _prune_pending(self, state: Dict[str, Any], now: float) -> List[Dict[str, Any]]:
        valid: List[Dict[str, Any]] = []
        raw_pending = state.get("pending_pairs", [])
        if not isinstance(raw_pending, list):
            raw_pending = []
        for item in raw_pending:
            if not isinstance(item, dict):
                continue
            try:
                expires_at = float(item.get("expires_at", 0))
            except (TypeError, ValueError):
                expires_at = 0
            if expires_at > now:
                valid.append(item)
        state["pending_pairs"] = valid
        return valid

    @_serialized
    def create_pairing(self, label: str = "mobile") -> Dict[str, str]:
        state = self.load()
        now = time.time()
        pending = self._prune_pending(state, now)
        if len(pending) >= max(1, int(self.max_pending_pairs)):
            self.save(state)
            raise RuntimeError("too many pending node pairings; complete or wait for an existing code to expire")

        pair_code = secrets.token_hex(4)
        pair_secret = secrets.token_urlsafe(16)
        expires_at = now + max(30, int(self.pair_ttl_seconds))
        pairing = {
            "pair_code": pair_code,
            "pair_secret_hash": self._secret_digest(pair_secret),
            "label": str(label or "mobile"),
            "created_at": datetime.now().isoformat(),
            "expires_at": expires_at,
        }
        pending.append(pairing)
        self.save(state)
        # The plaintext secret is returned exactly once and is never written
        # to the local pairing database.
        return {
            "pair_code": pair_code,
            "pair_secret": pair_secret,
            "label": pairing["label"],
            "expires_at": str(expires_at),
        }

    @_serialized
    def register_node(self, pair_code: str, pair_secret: str, node_name: str, platform: str) -> Dict[str, Any]:
        state = self.load()
        now = time.time()
        pending = self._prune_pending(state, now)
        supplied_hash = self._secret_digest(pair_secret)
        match = None
        for item in pending:
            stored_hash = str(item.get("pair_secret_hash", ""))
            # Old plaintext pending secrets are not accepted: they have no
            # expiry metadata and are removed by _prune_pending.
            code_matches = hmac.compare_digest(str(item.get("pair_code", "")), str(pair_code))
            secret_matches = bool(stored_hash) and hmac.compare_digest(stored_hash, supplied_hash)
            if code_matches and secret_matches:
                match = item
        if not match:
            self.save(state)
            raise KeyError("invalid or expired pairing credentials")

        pending.remove(match)
        paired_at = datetime.now().isoformat()
        node = {
            "node_id": f"node_{secrets.token_hex(6)}",
            "name": str(node_name or "mobile"),
            "platform": str(platform or "unknown"),
            "paired_at": paired_at,
            "last_seen": paired_at,
            "screen": "",
            "camera": "",
            "location": {},
            "notifications": [],
        }
        state.setdefault("nodes", []).append(node)
        self.save(state)
        return node

    def list_nodes(self) -> List[Dict[str, Any]]:
        return self.load().get("nodes", [])

    def _find_node(self, node_id: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
        state = self.load()
        node = next((item for item in state.get("nodes", []) if item["node_id"] == node_id), None)
        if not node:
            raise KeyError(f"node not found: {node_id}")
        node["last_seen"] = datetime.now().isoformat()
        return state, node

    @_serialized
    def notify(self, node_id: str, message: str) -> Dict[str, Any]:
        state, node = self._find_node(node_id)
        event = {"message": message, "ts": datetime.now().isoformat()}
        node.setdefault("notifications", []).append(event)
        self.save(state)
        return event

    @_serialized
    def update_screen(self, node_id: str, payload: str):
        state, node = self._find_node(node_id)
        node["screen"] = payload
        self.save(state)

    @_serialized
    def update_camera(self, node_id: str, payload: str):
        state, node = self._find_node(node_id)
        node["camera"] = payload
        self.save(state)

    @_serialized
    def update_location(self, node_id: str, payload: Dict[str, Any]):
        state, node = self._find_node(node_id)
        node["location"] = payload
        self.save(state)

    def screen(self, node_id: str) -> str:
        _, node = self._find_node(node_id)
        return str(node.get("screen", ""))

    def camera(self, node_id: str) -> str:
        _, node = self._find_node(node_id)
        return str(node.get("camera", ""))

    def location(self, node_id: str) -> Dict[str, Any]:
        _, node = self._find_node(node_id)
        return dict(node.get("location", {}))
