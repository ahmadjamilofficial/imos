from __future__ import annotations

import asyncio

from imos.dashboard_runtime import ApprovalManager, _redact


def test_approval_manager_waits_for_explicit_dashboard_decision():
    manager = ApprovalManager(timeout_seconds=2)

    async def exercise():
        pending = asyncio.create_task(manager.request(
            "github.create_pull_request",
            "Creating a pull request changes external repository state.",
            {"repository": "owner/repo", "token": "should-never-be-visible"},
        ))
        for _ in range(50):
            items = manager.list_pending()
            if items:
                break
            await asyncio.sleep(0.01)
        assert len(items) == 1
        assert items[0]["arguments"]["token"] == "[REDACTED]"
        assert "should-never-be-visible" not in str(items)
        assert manager.resolve(items[0]["id"], True) is True
        assert await pending is True

    asyncio.run(exercise())


def test_approval_manager_denial_and_timeout_fail_closed():
    manager = ApprovalManager(timeout_seconds=0)

    async def exercise():
        assert await manager.request("shell", "destructive command", {}) is False

    asyncio.run(exercise())


def test_runtime_argument_redaction_handles_nested_credentials():
    value = _redact({
        "safe": "visible",
        "headers": {"Authorization": "Bearer abc.def.ghi"},
        "note": "github_token=ghp_supersecret",
        "nested": [{"client_secret": "private"}],
    })
    assert value["safe"] == "visible"
    assert value["headers"]["Authorization"] == "[REDACTED]"
    assert value["nested"][0]["client_secret"] == "[REDACTED]"
    assert "abc.def.ghi" not in str(value)
    assert value["note"] == "github_token=[REDACTED]"
    assert "ghp_supersecret" not in str(value)
