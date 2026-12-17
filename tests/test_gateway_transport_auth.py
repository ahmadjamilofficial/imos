from __future__ import annotations

import asyncio
import json
from types import SimpleNamespace

from gateway_runtime.server import GatewayServer


class FakeAuth:
    def __init__(self, enabled=False, accepted=False):
        self.enabled = enabled
        self.accepted = accepted
        self.seen_headers = None

    def requires_auth(self, deployment_mode):
        return self.enabled or str(deployment_mode).lower() == "cloud"

    def request_authenticated(self, headers):
        self.seen_headers = headers
        return self.accepted and headers.get("Authorization") == "Bearer valid-token"


class FakeRuntime:
    def __init__(self, deployment_mode="local", auth_enabled=False, accepted=False):
        self.config = SimpleNamespace(deployment_mode=deployment_mode)
        self.auth = FakeAuth(auth_enabled, accepted)
        self.status_calls = 0

    def gateway_status(self):
        self.status_calls += 1
        return {"status": "ok"}


class FakeWebSocket:
    def __init__(self, remote_address, headers=None):
        self.remote_address = remote_address
        self.request = SimpleNamespace(headers=headers or {})
        self.sent = []
        self.closed = None
        self.messages = [json.dumps({"id": "1", "method": "gateway.status", "params": {}})]

    def __aiter__(self):
        self._messages = iter(self.messages)
        return self

    async def __anext__(self):
        try:
            return next(self._messages)
        except StopIteration:
            raise StopAsyncIteration

    async def send(self, message):
        self.sent.append(json.loads(message))

    async def close(self, code=1000, reason=""):
        self.closed = (code, reason)


def test_remote_gateway_websocket_requires_bearer_authentication():
    runtime = FakeRuntime()
    websocket = FakeWebSocket(("192.0.2.20", 12345), {"authorization": "Bearer wrong"})

    asyncio.run(GatewayServer(runtime).handle_socket(websocket))

    assert runtime.status_calls == 0
    assert websocket.sent[0]["ok"] is False
    assert "authentication required" in websocket.sent[0]["error"]
    assert websocket.closed[0] == 1008


def test_remote_gateway_websocket_accepts_valid_bearer_token():
    runtime = FakeRuntime(accepted=True)
    websocket = FakeWebSocket(("192.0.2.20", 12345), {"authorization": "Bearer valid-token"})

    asyncio.run(GatewayServer(runtime).handle_socket(websocket))

    assert runtime.status_calls == 1
    assert websocket.sent[0]["ok"] is True
    assert runtime.auth.seen_headers["Authorization"] == "Bearer valid-token"


def test_loopback_gateway_connection_remains_available_in_local_mode():
    runtime = FakeRuntime()
    websocket = FakeWebSocket(("127.0.0.1", 12345))

    asyncio.run(GatewayServer(runtime).handle_socket(websocket))

    assert runtime.status_calls == 1
    assert websocket.sent[0]["ok"] is True


def test_cloud_gateway_requires_auth_even_for_loopback_clients():
    runtime = FakeRuntime(deployment_mode="cloud")
    websocket = FakeWebSocket(("127.0.0.1", 12345))

    asyncio.run(GatewayServer(runtime).handle_socket(websocket))

    assert runtime.status_calls == 0
    assert websocket.sent[0]["ok"] is False
