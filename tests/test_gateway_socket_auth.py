from __future__ import annotations

import asyncio
from types import SimpleNamespace

from gateway_runtime.server import GatewayServer
from gateway_runtime.dashboard import DashboardServer


class FakeAuth:
    def __init__(self, enabled: bool = False):
        self.enabled = enabled

    def requires_auth(self, deployment_mode: str) -> bool:
        return self.enabled or deployment_mode == "cloud"

    def request_authenticated(self, headers) -> bool:
        authorization = str(headers.get("Authorization", ""))
        cookie = str(headers.get("Cookie", ""))
        return authorization == "Bearer test-token" or cookie == "connect_session=valid-session"


class FakeSocket:
    def __init__(self, headers=None):
        self.request = SimpleNamespace(headers=headers or {})
        self.closed = None
        self.sent = []

    def __aiter__(self):
        async def messages():
            if False:
                yield ""
        return messages()

    async def close(self, code: int, reason: str):
        self.closed = (code, reason)

    async def send(self, payload: str):
        self.sent.append(payload)


def make_server(host: str = "127.0.0.1", deployment_mode: str = "local", auth_enabled: bool = False):
    runtime = SimpleNamespace(
        config=SimpleNamespace(host=host, deployment_mode=deployment_mode),
        auth=FakeAuth(auth_enabled),
    )
    return GatewayServer(runtime)


def test_loopback_local_gateway_remains_usable_without_auth():
    server = make_server()
    socket = FakeSocket()

    asyncio.run(server.handle_socket(socket))

    assert socket.closed is None


def test_cloud_gateway_rejects_unauthenticated_websocket():
    server = make_server(deployment_mode="cloud")
    socket = FakeSocket()

    asyncio.run(server.handle_socket(socket))

    assert socket.closed == (GatewayServer.UNAUTHORIZED_CLOSE_CODE, "authentication required")


def test_non_loopback_bind_requires_auth_even_in_local_mode():
    server = make_server(host="0.0.0.0", deployment_mode="local")
    socket = FakeSocket()

    asyncio.run(server.handle_socket(socket))

    assert socket.closed == (GatewayServer.UNAUTHORIZED_CLOSE_CODE, "authentication required")


def test_remote_gateway_accepts_valid_bearer_token():
    server = make_server(host="0.0.0.0")
    socket = FakeSocket({"Authorization": "Bearer test-token"})

    asyncio.run(server.handle_socket(socket))

    assert socket.closed is None


def test_remote_gateway_accepts_valid_session_cookie():
    server = make_server(host="localhost", deployment_mode="cloud")
    socket = FakeSocket({"Cookie": "connect_session=valid-session"})

    asyncio.run(server.handle_socket(socket))

    assert socket.closed is None


def test_remote_gateway_supports_legacy_websockets_request_headers():
    server = make_server(host="0.0.0.0")
    socket = FakeSocket()
    socket.request = None
    socket.request_headers = {"Authorization": "Bearer test-token"}

    asyncio.run(server.handle_socket(socket))

    assert socket.closed is None

def test_loopback_dashboard_does_not_require_auth_by_default():
    runtime = SimpleNamespace(
        auth=FakeAuth(),
        config=SimpleNamespace(deployment_mode="local", dashboard_host="127.0.0.1"),
    )
    handler = DashboardServer(runtime, host="127.0.0.1").make_handler()
    instance = object.__new__(handler)

    assert handler._auth_required(instance) is False


def test_externally_bound_dashboard_requires_auth():
    runtime = SimpleNamespace(
        auth=FakeAuth(),
        config=SimpleNamespace(deployment_mode="local", dashboard_host="0.0.0.0"),
    )
    handler = DashboardServer(runtime, host="0.0.0.0").make_handler()
    instance = object.__new__(handler)

    assert handler._auth_required(instance) is True
