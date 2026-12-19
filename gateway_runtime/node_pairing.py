from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import threading
import time
import uuid
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional


MAX_NODE_PAYLOAD_BYTES = 5 * 1024 * 1024
MAX_LOCATION_PAYLOAD_BYTES = 16 * 1024


@dataclass
class NodePairingStore:
    path: Path
    pairing_ttl_seconds: int = 300
    max_pending_pairs: int = 10
    max_pair_attempts: int = 5
    # Backward-compatible constructor alias used by earlier local configs/tests.
    pair_ttl_seconds: Optional[int] = None
    _lock: threading.RLock = field(default_factory=threading.RLock, init=False, repr=False)

    def __post_init__(self):
        self.path = Path(self.path)
        if self.pair_ttl_seconds is not None:
            self.pairing_ttl_seconds = int(self.pair_ttl_seconds)
        self.max_pending_pairs = max(1, int(self.max_pending_pairs))
        self.max_pair_attempts = max(1, int(self.max_pair_attempts))
        self.path.parent.mkdir(parents=True, exist_ok=True)

    @staticmethod
    def _now_iso() -> str:
        return datetime.now(timezone.utc).isoformat()

    @staticmethod
    def _hash(value: str) -> str:
        return hashlib.sha256(str(value).encode("utf-8")).hexdigest()

    def _default(self) -> Dict[str, Any]:
        return {"pending_pairs": [], "nodes": []}

    def load(self) -> Dict[str, Any]:
        with self._lock:
            if self.path.is_symlink():
                raise ValueError("node state file must not be a symlink")
            if not self.path.exists():
                return self._default()
            try:
                data = json.loads(self.path.read_text(encoding="utf-8"))
                if not isinstance(data, dict):
                    return self._default()
                merged = self._default()
                pending = data.get("pending_pairs", [])
                nodes = data.get("nodes", [])
                # Discard legacy plaintext pair credentials during migration.
                merged["pending_pairs"] = [
                    item for item in pending
                    if isinstance(item, dict)
                    and item.get("pair_code_hash")
                    and item.get("pair_secret_hash")
                ] if isinstance(pending, list) else []
                merged["nodes"] = [item for item in nodes if isinstance(item, dict)] if isinstance(nodes, list) else []
                return merged
            except (OSError, ValueError, TypeError):
                return self._default()

    def save(self, state: Dict[str, Any]):
        with self._lock:
            if self.path.is_symlink():
                raise ValueError("node state file must not be a symlink")
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_name(self.path.name + "." + uuid.uuid4().hex + ".tmp")
            temporary.write_text(json.dumps(state, indent=2), encoding="utf-8")
            try:
                os.chmod(temporary, 0o600)
            except OSError:
                pass
            temporary.replace(self.path)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass

    def _prune_pending(self, state: Dict[str, Any]) -> bool:
        now = time.time()
        pending = state.get("pending_pairs", [])
        kept = []
        for item in pending:
            try:
                if float(item.get("expires_at", 0)) > now and int(item.get("attempts", 0)) < self.max_pair_attempts:
                    kept.append(item)
            except (TypeError, ValueError):
                continue
        changed = len(kept) != len(pending)
        state["pending_pairs"] = kept
        return changed

    def create_pairing(self, label: str = "mobile") -> Dict[str, Any]:
        with self._lock:
            state = self.load()
            self._prune_pending(state)
            pending = state.setdefault("pending_pairs", [])
            if len(pending) >= self.max_pending_pairs:
                self.save(state)
                raise RuntimeError("too many pending node pairings; complete or wait for an existing code to expire")
            pair_code = secrets.token_hex(4).upper()
            pair_secret = secrets.token_urlsafe(32)
            expires_at = time.time() + max(30, int(self.pairing_ttl_seconds))
            pairing = {
                "pair_code_hash": self._hash(pair_code),
                "pair_secret_hash": self._hash(pair_secret),
                "label": str(label or "mobile").strip()[:80] or "mobile",
                "created_at": self._now_iso(),
                "expires_at": expires_at,
                "attempts": 0,
            }
            pending.append(pairing)
            self.save(state)
            return {
                "pair_code": pair_code,
                "pair_secret": pair_secret,
                "label": pairing["label"],
                "expires_at": expires_at,
            }

    def register_node(self, pair_code: str, pair_secret: str, node_name: str, platform: str) -> Dict[str, Any]:
        with self._lock:
            state = self.load()
            self._prune_pending(state)
            pending = state.get("pending_pairs", [])
            code_hash = self._hash(str(pair_code or "").strip().upper())
            secret_hash = self._hash(str(pair_secret or "").strip())
            matched = None
            for item in pending:
                if hmac.compare_digest(str(item.get("pair_code_hash", "")), code_hash):
                    matched = item
                    break
            if matched is None:
                self.save(state)
                raise PermissionError("invalid or expired pairing credentials")
            if not hmac.compare_digest(str(matched.get("pair_secret_hash", "")), secret_hash):
                matched["attempts"] = int(matched.get("attempts", 0)) + 1
                if matched["attempts"] >= self.max_pair_attempts:
                    pending.remove(matched)
                self.save(state)
                raise PermissionError("invalid or expired pairing credentials")

            pending.remove(matched)
            node_token = secrets.token_urlsafe(32)
            now = self._now_iso()
            node = {
                "node_id": f"node_{secrets.token_hex(12)}",
                "name": str(node_name or "mobile").strip()[:80] or "mobile",
                "platform": str(platform or "unknown").strip()[:40] or "unknown",
                "paired_at": now,
                "last_seen": now,
                "node_token_hash": self._hash(node_token),
                "screen": "",
                "camera": "",
                "location": {},
                "notifications": [],
            }
            state.setdefault("nodes", []).append(node)
            self.save(state)
            # The raw token is returned once and is never persisted.
            return {**node, "node_token_hash": None, "node_token": node_token}

    def _find_node(self, state: Dict[str, Any], node_id: str) -> Dict[str, Any]:
        node = next((item for item in state.get("nodes", []) if item.get("node_id") == node_id), None)
        if not node:
            raise KeyError(f"node not found: {node_id}")
        return node

    def _find_authenticated_node(self, state: Dict[str, Any], node_id: str, node_token: Optional[str]) -> Dict[str, Any]:
        node = self._find_node(state, node_id)
        stored_hash = str(node.get("node_token_hash") or "")
        if not node_token or not stored_hash or not hmac.compare_digest(stored_hash, self._hash(node_token)):
            raise PermissionError("valid node bearer token required")
        return node

    def authenticate_node(self, node_id: str, node_token: str) -> bool:
        with self._lock:
            state = self.load()
            try:
                node = self._find_authenticated_node(state, node_id, node_token)
            except (KeyError, PermissionError):
                return False
            node["last_seen"] = self._now_iso()
            self.save(state)
            return True

    def rotate_node_token(self, node_id: str, current_token: str) -> str:
        with self._lock:
            state = self.load()
            node = self._find_authenticated_node(state, node_id, current_token)
            new_token = secrets.token_urlsafe(32)
            node["node_token_hash"] = self._hash(new_token)
            node["last_seen"] = self._now_iso()
            self.save(state)
            return new_token

    def revoke_node(self, node_id: str) -> bool:
        with self._lock:
            state = self.load()
            nodes = state.get("nodes", [])
            remaining = [item for item in nodes if item.get("node_id") != node_id]
            if len(remaining) == len(nodes):
                return False
            state["nodes"] = remaining
            self.save(state)
            return True

    def list_nodes(self) -> List[Dict[str, Any]]:
        with self._lock:
            nodes = self.load().get("nodes", [])
            sensitive = {"node_token", "node_token_hash", "pair_code", "pair_code_hash", "pair_secret", "pair_secret_hash"}
            return [{key: value for key, value in node.items() if key not in sensitive} for node in nodes]

    def notify(self, node_id: str, message: str) -> Dict[str, Any]:
        with self._lock:
            state = self.load()
            node = self._find_node(state, node_id)
            clean_message = str(message or "").strip()
            if not clean_message:
                raise ValueError("notification message is required")
            event = {"message": clean_message[:2000], "ts": self._now_iso()}
            notifications = node.setdefault("notifications", [])
            notifications.append(event)
            node["notifications"] = notifications[-100:]
            node["last_seen"] = self._now_iso()
            self.save(state)
            return event

    def _validate_payload(self, payload: str) -> str:
        value = str(payload or "")
        if len(value.encode("utf-8")) > MAX_NODE_PAYLOAD_BYTES:
            raise ValueError("node payload exceeds the 5 MiB limit")
        return value

    def update_screen(self, node_id: str, payload: str, node_token: Optional[str] = None):
        with self._lock:
            state = self.load()
            node = self._find_authenticated_node(state, node_id, node_token)
            node["screen"] = self._validate_payload(payload)
            node["last_seen"] = self._now_iso()
            self.save(state)

    def update_camera(self, node_id: str, payload: str, node_token: Optional[str] = None):
        with self._lock:
            state = self.load()
            node = self._find_authenticated_node(state, node_id, node_token)
            node["camera"] = self._validate_payload(payload)
            node["last_seen"] = self._now_iso()
            self.save(state)

    def update_location(self, node_id: str, payload: Dict[str, Any], node_token: Optional[str] = None):
        with self._lock:
            state = self.load()
            node = self._find_authenticated_node(state, node_id, node_token)
            if payload is not None and not isinstance(payload, dict):
                raise ValueError("location payload must be an object")
            encoded = json.dumps(payload or {})
            if len(encoded.encode("utf-8")) > MAX_LOCATION_PAYLOAD_BYTES:
                raise ValueError("location payload exceeds the 16 KiB limit")
            node["location"] = payload or {}
            node["last_seen"] = self._now_iso()
            self.save(state)

    def screen(self, node_id: str) -> str:
        with self._lock:
            node = self._find_node(self.load(), node_id)
            return str(node.get("screen", ""))

    def camera(self, node_id: str) -> str:
        with self._lock:
            node = self._find_node(self.load(), node_id)
            return str(node.get("camera", ""))

    def location(self, node_id: str) -> Dict[str, Any]:
        with self._lock:
            node = self._find_node(self.load(), node_id)
            payload = node.get("location", {})
            return dict(payload) if isinstance(payload, dict) else {}
