from __future__ import annotations

import json
import threading
from http.server import ThreadingHTTPServer
from types import SimpleNamespace
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from gateway_runtime.dashboard import DashboardServer
from gateway_runtime.node_client import render_node_client_html
from gateway_runtime.node_pairing import NodePairingStore


class FakeAuth:
    def __init__(self, required: bool = False):
        self.required = required

    def requires_auth(self, deployment_mode: str) -> bool:
        return self.required or deployment_mode == "cloud"

    def request_authenticated(self, headers) -> bool:
        return False


class FakeRuntime:
    def __init__(self, tmp_path, *, cloud: bool = False):
        self.config = SimpleNamespace(deployment_mode="cloud" if cloud else "local", dashboard_host="127.0.0.1", webhook_bearer_token="")
        self.auth = FakeAuth(required=cloud)
        self.nodes = NodePairingStore(tmp_path / "nodes.json")


def _post(base_url: str, path: str, payload: dict, token: str = ""):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    request = Request(
        base_url + path,
        data=json.dumps(payload).encode("utf-8"),
        headers=headers,
        method="POST",
    )
    try:
        with urlopen(request, timeout=3) as response:
            return response.status, json.loads(response.read().decode("utf-8"))
    except HTTPError as error:
        return error.code, json.loads(error.read().decode("utf-8"))


def _serve(runtime):
    server = ThreadingHTTPServer(("127.0.0.1", 0), DashboardServer(runtime).make_handler())
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, thread, f"http://127.0.0.1:{server.server_port}"


def test_node_http_pair_register_and_authenticated_updates(tmp_path):
    runtime = FakeRuntime(tmp_path)
    server, thread, base = _serve(runtime)
    try:
        status, pairing = _post(base, "/api/node/pair", {"label": "test phone"})
        assert status == 200
        status, registered = _post(base, "/api/node/register", {
            "pair_code": pairing["pair_code"],
            "pair_secret": pairing["pair_secret"],
            "node_name": "Test Phone",
            "platform": "test",
        })
        assert status == 200
        node_id = registered["node_id"]
        token = registered["node_token"]

        # A token in JSON is deliberately not accepted as authentication.
        status, _ = _post(base, "/api/node/screen", {
            "node_id": node_id,
            "node_token": token,
            "screen": "must not be accepted",
        })
        assert status == 401

        for path, payload in [
            ("/api/node/screen", {"node_id": node_id, "screen": "screen text"}),
            ("/api/node/camera", {"node_id": node_id, "camera": "camera payload"}),
            ("/api/node/location", {"node_id": node_id, "location": {"lat": 1.0, "lng": 2.0}}),
        ]:
            status, result = _post(base, path, payload, token)
            assert status == 200
            assert result["ok"] is True

        assert runtime.nodes.screen(node_id) == "screen text"
        assert runtime.nodes.camera(node_id) == "camera payload"
        assert runtime.nodes.location(node_id) == {"lat": 1.0, "lng": 2.0}
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_cloud_node_updates_use_node_token_not_dashboard_cookie(tmp_path):
    runtime = FakeRuntime(tmp_path, cloud=True)
    pairing = runtime.nodes.create_pairing("cloud phone")
    registered = runtime.nodes.register_node(
        pairing["pair_code"], pairing["pair_secret"], "Cloud Phone", "test"
    )
    server, thread, base = _serve(runtime)
    try:
        # Pair creation requires the dashboard user's authentication in cloud mode.
        status, _ = _post(base, "/api/node/pair", {"label": "unauthenticated"})
        assert status == 401

        # A previously paired node can update using its own scoped bearer token.
        status, result = _post(
            base,
            "/api/node/screen",
            {"node_id": registered["node_id"], "screen": "cloud update"},
            registered["node_token"],
        )
        assert status == 200
        assert result["ok"] is True
        assert runtime.nodes.screen(registered["node_id"]) == "cloud update"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_node_http_rejects_oversized_request_before_processing(tmp_path):
    runtime = FakeRuntime(tmp_path)
    server, thread, base = _serve(runtime)
    try:
        status, result = _post(
            base,
            "/api/node/location",
            {"node_id": "node_missing", "location": {"blob": "x" * (20 * 1024)}},
            "irrelevant-token",
        )
        assert status == 413
        assert result["error"] == "request body too large"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


def test_browser_node_client_sends_token_only_in_authorization_header():
    html = render_node_client_html()
    assert 'headers["Authorization"] = "Bearer " + nodeToken' in html
    assert "node_token: nodeToken" not in html
