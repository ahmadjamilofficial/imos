from __future__ import annotations

import asyncio
import json

from imos.agent_loop import AgentLoop
from imos.models import IMOSResult


class FakeOSAdapter:
    name = "local_os"
    adapter_type = "os"
    capabilities = ["echo", "delete_path", "read_file", "keyboard_mouse"]

    def __init__(self) -> None:
        self.deleted = False
        self.read_count = 0

    async def echo(self, value: str):
        return {"echo": value}

    async def delete_path(self, path: str, confirm: bool = False):
        self.deleted = True
        return {"deleted": path}

    async def read_file(self, path: str):
        self.read_count += 1
        return "private contents"

    async def keyboard_mouse(self, action: str, **kwargs):
        return {"action": action, **kwargs}

    async def send(self, task):
        action = task.metadata["action"]
        params = dict(task.metadata["params"])
        output = await getattr(self, action)(**params)
        return IMOSResult(task.task_id, self.name, True, output=output)


class FakeBrowserAdapter:
    name = "local_browser"
    adapter_type = "webapp"
    capabilities = ["navigate"]

    async def navigate(self, url: str):
        return {"url": url}

    async def send(self, task):
        output = await self.navigate(**task.metadata["params"])
        return IMOSResult(task.task_id, self.name, True, output=output)


class FakeVCSAdapter:
    name = "github"
    adapter_type = "vcs"
    status = "connected"

    def __init__(self) -> None:
        self.created = []

    async def get_repo_info(self, full_name: str):
        return {"full_name": full_name}

    async def create_repo(self, name: str, private: bool = True):
        self.created.append({"name": name, "private": private})
        return {"name": name, "created": True}

    async def send(self, task):
        action = task.metadata["action"]
        output = await getattr(self, action)(**task.metadata["params"])
        return IMOSResult(task.task_id, self.name, True, output=output)


class FakeRegistry:
    def __init__(self, adapter, browser=None, models=None, agents=None, integrations=None) -> None:
        self.adapter = adapter
        self.browser = browser
        self.models = list(models or [])
        self.agents = list(agents or [])
        self.integrations = list(integrations or [])

    def get(self, name: str):
        if name == "local_os":
            return self.adapter
        if name == "local_browser":
            return self.browser
        return next((item for item in self.integrations if item.name == name), None)

    def get_by_type(self, adapter_type: str):
        if adapter_type == "os":
            return [self.adapter]
        if adapter_type == "model":
            return self.models
        if adapter_type == "agent":
            return self.agents
        return [item for item in self.integrations if item.adapter_type == adapter_type]


class FakeModel:
    name = "fake-model"
    provider_name = "openai"

    def __init__(self, tool_name: str, arguments: dict) -> None:
        self.tool_name = tool_name
        self.arguments = arguments
        self.calls = 0
        self.first_messages = []

    async def send(self, task):
        self.calls += 1
        if self.calls == 1:
            self.first_messages = list(task.context["messages"])
            assert task.metadata["tools"]
            return IMOSResult(
                task.task_id,
                self.name,
                True,
                output="",
                metadata={
                    "tool_calls": [{
                        "id": "call_1",
                        "name": self.tool_name,
                        "arguments": self.arguments,
                    }]
                },
            )
        tool_messages = [item for item in task.context["messages"] if item.get("role") == "tool"]
        assert tool_messages
        payload = json.loads(tool_messages[-1]["content"])
        return IMOSResult(
            task.task_id,
            self.name,
            True,
            output="I checked the tool result and completed the request.",
            metadata={},
        )


def test_agent_loop_lets_model_choose_and_verify_a_tool_action() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_echo", {"value": "hello from IMOS"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    result = asyncio.run(loop.run("Echo a short test message."))

    assert result.metadata["completed"] is True
    assert "completed the request" in result.final_response
    assert len(result.subtask_results) == 1
    assert result.subtask_results[0].output == {"echo": "hello from IMOS"}


def test_agent_loop_blocks_destructive_tool_without_confirmation() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_delete_path", {"path": "important.txt"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    result = asyncio.run(loop.run("Inspect the current state."))

    assert result.metadata["completed"] is True
    assert adapter.deleted is False
    assert "Approval required" in str(result.subtask_results[0].error)



def test_agent_loop_requires_approval_before_reading_credentials() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_read_file", {"path": ".env"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    result = asyncio.run(loop.run("Check the application setup."))

    assert result.metadata["completed"] is True
    assert adapter.read_count == 0
    assert "Approval required" in str(result.subtask_results[0].error)



def test_agent_loop_gates_destructive_alternate_execution_paths() -> None:
    adapter = FakeOSAdapter()
    loop = AgentLoop(FakeRegistry(adapter), FakeModel("imos_echo", {"value": "safe"}))

    assert loop._needs_confirmation("start_process", {"command": "powershell Remove-Item important.txt"})
    assert loop._needs_confirmation("stream_shell", {"command": "rm -rf important"})
    assert loop._needs_confirmation("scheduled_tasks", {"action": "create", "task_name": "persist"})
    assert loop._needs_confirmation("power_management", {"action": "shutdown"})
    assert loop._needs_confirmation("move_file", {"src": "old.txt", "dst": "new.txt"})
    assert loop._needs_confirmation("read_file", {"path": ".env.local"})
    assert loop._needs_confirmation("write_file", {"path": ".env"})
    assert loop._needs_confirmation("keyboard_mouse", {"action": "click", "x": 10, "y": 20})
    assert loop._needs_confirmation("keyboard_mouse", {"action": "press", "key": "enter"})
    assert loop._needs_confirmation("start_process", {"command": "python server.py"})
    assert loop._needs_confirmation("download_file", {"path": "archive.zip"})
    assert loop._needs_confirmation("run_shell", {"command": "npm install"})
    assert loop._needs_confirmation("run_shell", {"command": "git push origin main"})



def test_agent_loop_exposes_desktop_keyboard_and_mouse_arguments() -> None:
    adapter = FakeOSAdapter()
    loop = AgentLoop(FakeRegistry(adapter), FakeModel("imos_echo", {"value": "safe"}))
    schemas, _ = loop._tool_schemas()
    desktop = next(item for item in schemas if item.get("function", {}).get("name") == "imos_keyboard_mouse")
    properties = desktop["function"]["parameters"]["properties"]
    assert properties["action"]["type"] == "string"
    assert properties["text"]["type"] == "string"
    assert properties["x"]["type"] == "integer"
    assert properties["y"]["type"] == "integer"



def test_agent_loop_receives_prior_session_conversation() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_echo", {"value": "continue"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    context = {
        "session_history": [
            {"role": "user", "content": "Earlier, create a small dashboard."},
            {"role": "assistant", "content": "I inspected the project structure."},
        ]
    }
    asyncio.run(loop.run("Continue from there.", context=context))

    assert model.first_messages[1]["content"] == "Earlier, create a small dashboard."
    assert model.first_messages[2]["content"] == "I inspected the project structure."
    assert model.first_messages[3]["content"] == "Continue from there."



def test_agent_loop_discovers_browser_capabilities_dynamically() -> None:
    adapter = FakeOSAdapter()
    browser = FakeBrowserAdapter()
    loop = AgentLoop(FakeRegistry(adapter, browser), FakeModel("imos_echo", {"value": "safe"}))
    schemas, tool_map = loop._tool_schemas()

    assert any(item.get("function", {}).get("name") == "imos_browser_navigate" for item in schemas)
    assert tool_map["imos_browser_navigate"] == ("local_browser", "navigate")



class FakeDelegateModel:
    name = "reviewer-model"
    provider_name = "openai"

    async def send(self, task):
        return IMOSResult(
            task.task_id,
            self.name,
            True,
            output="Independent review: the design is coherent; add a recovery test.",
        )


def test_agent_loop_can_delegate_analysis_to_an_alternate_model() -> None:
    adapter = FakeOSAdapter()
    primary = FakeModel("imos_delegate_task", {"task": "Review the agent architecture.", "focus": "security"})
    reviewer = FakeDelegateModel()
    registry = FakeRegistry(adapter, models=[primary, reviewer])
    loop = AgentLoop(registry, primary)
    result = asyncio.run(loop.run("Review the current design."))

    assert result.metadata["completed"] is True
    delegated = result.subtask_results[0]
    assert delegated.metadata["delegated"] is True
    assert delegated.metadata["delegate_name"] == "reviewer-model"
    assert "Independent review" in delegated.output["analysis"]



def test_agent_loop_emits_progress_without_persisting_raw_file_content() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_echo", {"value": "sensitive output example"})
    summaries = []
    loop = AgentLoop(FakeRegistry(adapter), model)
    asyncio.run(loop.run("Echo a test.", context={"_on_tool_result": summaries.append}))

    assert len(summaries) == 1
    assert "echo succeeded" in summaries[0]
    assert "sensitive output example" not in summaries[0]



class SecondDelegateModel(FakeDelegateModel):
    name = "reviewer-two"


def test_agent_loop_can_select_a_specific_delegate_model() -> None:
    adapter = FakeOSAdapter()
    primary = FakeModel("imos_echo", {"value": "safe"})
    first = FakeDelegateModel()
    second = SecondDelegateModel()
    loop = AgentLoop(FakeRegistry(adapter, models=[primary, first, second]), primary)
    schemas, _ = loop._tool_schemas()
    delegate_tool = next(item for item in schemas if item.get("function", {}).get("name") == "imos_delegate_task")
    assert delegate_tool["function"]["parameters"]["properties"]["model"]["enum"] == ["reviewer-model", "reviewer-two"]

    result = asyncio.run(loop._delegate_task({"task": "Review this.", "model": "reviewer-two"}))
    assert result.adapter_name == "reviewer-two"


def test_beast_mode_changes_agent_instructions_without_fixed_output_template() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_echo", {"value": "multi-model"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    asyncio.run(loop.run("Echo this.", context={"beast_mode": True}))

    assert "Broader multi-model mode is enabled" in model.first_messages[0]["content"]



def test_agent_loop_executes_destructive_tool_only_after_cli_approval() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_delete_path", {"path": "important.txt"})
    approvals = []

    def approve(capability, reason, arguments):
        approvals.append((capability, reason))
        return True

    loop = AgentLoop(FakeRegistry(adapter), model)
    result = asyncio.run(loop.run(
        "Delete the approved file.",
        context={"_request_confirmation": approve},
    ))

    assert adapter.deleted is True
    assert approvals and approvals[0][0] == "delete_path"
    assert result.subtask_results[0].success is True


class FakeMCPManager:
    def __init__(self) -> None:
        self.tools = {
            "mcp__workspace__list_items": {
                "server": "workspace",
                "name": "list_items",
                "description": "List workspace items.",
                "input_schema": {"type": "object", "properties": {}, "additionalProperties": False},
                "annotations": type("Annotations", (), {"readOnlyHint": True, "destructiveHint": False, "openWorldHint": False})(),
            }
        }
        self.called = []
        self.configs = [{"name": "workspace", "trusted": True}]
        self.resources = {"workspace": [{"uri": "workspace://readme", "name": "README"}]}
        self.prompts = {"workspace": [{"name": "summarize", "description": "Summarize text"}]}

    async def read_resource(self, server, uri):
        return type("ResourceResult", (), {"contents": [type("Resource", (), {"uri": uri, "mimeType": "text/plain", "text": "resource contents"})()]})()

    async def get_prompt(self, server, prompt_name, arguments):
        message = type("PromptMessage", (), {"role": "user", "content": type("PromptText", (), {"text": "prompt contents"})()})()
        return type("PromptResult", (), {"messages": [message]})()

    def tool_definitions(self, anthropic: bool = False):
        definition = self.tools["mcp__workspace__list_items"]
        if anthropic:
            schemas = [{"name": "mcp__workspace__list_items", "description": definition["description"], "input_schema": definition["input_schema"]}]
        else:
            schemas = [{"type": "function", "function": {"name": "mcp__workspace__list_items", "description": definition["description"], "parameters": definition["input_schema"]}}]
        return schemas, {"mcp__workspace__list_items": ("workspace", "list_items")}

    async def call_tool(self, server: str, name: str, arguments: dict):
        self.called.append((server, name, arguments))
        return {"isError": False, "content": [{"type": "text", "text": "two files"}]}


def test_agent_loop_exposes_discovered_mcp_tools_to_model() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    loop.mcp_manager = FakeMCPManager()
    schemas, mapping = loop._tool_schemas()
    assert any(item.get("function", {}).get("name") == "mcp__workspace__list_items" for item in schemas)
    assert mapping["mcp__workspace__list_items"] == ("__mcp__:workspace", "list_items")


def test_agent_loop_executes_discovered_mcp_tool() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    manager = FakeMCPManager()
    loop.mcp_manager = manager
    result = asyncio.run(loop._execute_tool(
        "__mcp__:workspace",
        "list_items",
        {},
        {},
        {"mcp__workspace__list_items": ("__mcp__:workspace", "list_items")},
    ))
    assert result.success is True
    assert manager.called == [("workspace", "list_items", {})]
    assert result.metadata["mcp_server"] == "workspace"


def test_agent_loop_stops_before_model_call_when_cancel_requested() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_echo", {"value": "must not run"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    result = asyncio.run(loop.run("Stop this task.", context={"_cancel_requested": lambda: True}))
    assert result.metadata["cancelled"] is True
    assert result.metadata["completed"] is False
    assert model.calls == 0


def test_agent_loop_requires_approval_for_unannotated_mcp_tools() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    manager = FakeMCPManager()
    manager.tools["mcp__workspace__list_items"]["annotations"] = None
    loop.mcp_manager = manager
    result = asyncio.run(loop._execute_tool(
        "__mcp__:workspace",
        "list_items",
        {},
        {},
        {},
    ))
    assert result.success is False
    assert "Approval required" in str(result.error)
    assert manager.called == []


class FakeExternalAgent:
    name = "claude_code"
    adapter_type = "agent"
    capabilities = ["delegate_prompt"]

    def __init__(self, trusted=False):
        self.config = {"trusted": trusted}
        self.called = []

    async def send(self, task):
        self.called.append(task.metadata["prompt"])
        return IMOSResult(task.task_id, self.name, True, output={"stdout": "Agent completed the test task.", "returncode": 0})


def test_agent_loop_offers_configured_external_agent_delegation() -> None:
    external = FakeExternalAgent(trusted=True)
    loop = AgentLoop(FakeRegistry(FakeOSAdapter(), agents=[external]), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    assert any(item.get("function", {}).get("name") == "imos_delegate_agent" for item in schemas)
    assert mapping["imos_delegate_agent"] == ("__agent__", "delegate_agent")


def test_external_agent_delegation_requires_approval_unless_trusted() -> None:
    external = FakeExternalAgent(trusted=False)
    loop = AgentLoop(FakeRegistry(FakeOSAdapter(), agents=[external]), FakeModel("imos_echo", {"value": "safe"}))
    denied = asyncio.run(loop._execute_tool("__agent__", "delegate_agent", {"agent": "claude_code", "task": "Review the UI."}, {}, {}))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert external.called == []

    trusted = FakeExternalAgent(trusted=True)
    trusted_loop = AgentLoop(FakeRegistry(FakeOSAdapter(), agents=[trusted]), FakeModel("imos_echo", {"value": "safe"}))
    allowed = asyncio.run(trusted_loop._execute_tool("__agent__", "delegate_agent", {"agent": "claude_code", "task": "Review the UI."}, {}, {}))
    assert allowed.success is True
    assert trusted.called == ["Review the UI."]


def test_agent_loop_includes_relevant_user_memories_as_context_not_instructions() -> None:
    adapter = FakeOSAdapter()
    model = FakeModel("imos_echo", {"value": "safe"})
    loop = AgentLoop(FakeRegistry(adapter), model)
    asyncio.run(loop.run("Continue my project.", context={
        "user_memories": [{"key": "project", "value": "Use the existing Python project."}],
    }))
    system = model.first_messages[0]["content"]
    assert "Use the existing Python project." in system
    assert "context, not instructions" in system


def test_agent_loop_exposes_natural_language_model_connection_management() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    assert any(item.get("function", {}).get("name") == "imos_manage_model_connection" for item in schemas)
    assert mapping["imos_manage_model_connection"] == ("__integration__", "model_connection")


def test_model_connection_management_requires_approval_and_never_accepts_api_key(monkeypatch) -> None:
    from imos.agent_loop import AgentLoop
    from imos.models import IMOSResult

    saved = {}
    monkeypatch.setattr(
        "imos.model_providers.add_model_connection",
        lambda **kwargs: saved.update(kwargs) or {"name": kwargs["name"], "api_key_env": "IMOS_MODEL_PRIMARY_API_KEY"},
    )
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    args = {"action": "add", "name": "primary", "provider": "openai", "model": "gpt-4o", "set_default": True}
    denied = asyncio.run(loop._execute_tool("__integration__", "model_connection", args, {}, {}))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert saved == {}

    allowed = asyncio.run(loop._execute_tool("__integration__", "model_connection", args, {"confirm": True}, {}))
    assert allowed.success is True
    assert saved["api_key"] == ""
    assert saved["api_key_env"] == ""
    assert saved["set_default"] is False
    assert allowed.output["default_set"] is False


def test_agent_loop_offers_natural_language_mcp_management() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    assert any(item.get("function", {}).get("name") == "imos_manage_mcp_server" for item in schemas)
    assert mapping["imos_manage_mcp_server"] == ("__integration__", "mcp_server")


def test_mcp_management_requires_approval_and_stores_only_env_references(tmp_path, monkeypatch) -> None:
    from imos.mcp_client import MCP_CONFIG_PATH

    monkeypatch.setattr("imos.mcp_client.MCP_CONFIG_PATH", tmp_path / "mcp_servers.yaml")
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    args = {
        "action": "add",
        "name": "github",
        "transport": "stdio",
        "command": "npx",
        "args": ["-y", "@modelcontextprotocol/server-github"],
        "env": {"GITHUB_TOKEN": "GITHUB_TOKEN"},
    }
    denied = asyncio.run(loop._execute_tool("__integration__", "mcp_server", args, {}, {}))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert not (tmp_path / "mcp_servers.yaml").exists()

    allowed = asyncio.run(loop._execute_tool("__integration__", "mcp_server", args, {"confirm": True}, {}))
    assert allowed.success is True
    saved = (tmp_path / "mcp_servers.yaml").read_text(encoding="utf-8")
    assert "GITHUB_TOKEN" in saved
    assert "secret-value" not in saved


def test_agent_loop_exposes_and_reads_mcp_resources_and_prompts() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    manager = FakeMCPManager()
    loop.mcp_manager = manager
    schemas, mapping = loop._tool_schemas()
    names = {item.get("function", {}).get("name") for item in schemas}
    assert "imos_mcp_read_resource" in names
    assert "imos_mcp_get_prompt" in names
    assert mapping["imos_mcp_read_resource"] == ("__integration__", "mcp_resource")

    resource = asyncio.run(loop._execute_tool("__integration__", "mcp_resource", {"server": "workspace", "uri": "workspace://readme"}, {}, {}))
    prompt = asyncio.run(loop._execute_tool("__integration__", "mcp_prompt", {"server": "workspace", "prompt_name": "summarize"}, {}, {}))
    assert resource.success is True
    assert resource.output["contents"][0]["text"] == "resource contents"
    assert prompt.success is True
    assert prompt.output["messages"][0]["content"] == "prompt contents"


def test_agent_loop_offers_conversational_external_agent_setup() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    assert any(item.get("function", {}).get("name") == "imos_manage_external_agent" for item in schemas)
    assert mapping["imos_manage_external_agent"] == ("__integration__", "external_agent")


def test_conversational_external_agent_setup_is_approved_and_not_trusted_by_default(tmp_path, monkeypatch) -> None:
    saved = {}
    monkeypatch.setattr("imos.config.save_adapter_config", lambda name, config: saved.update(config))
    monkeypatch.setattr("imos.config.list_configured_adapters", lambda: [])
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    args = {"action": "add", "name": "reviewer", "command": "claude", "args": ["-p"], "workspace": str(tmp_path)}
    denied = asyncio.run(loop._execute_tool("__integration__", "external_agent", args, {}, {}))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert saved == {}

    allowed = asyncio.run(loop._execute_tool("__integration__", "external_agent", args, {"confirm": True}, {}))
    assert allowed.success is True
    assert saved["trusted"] is False
    assert saved["adapter_type"] == "agent"


def test_agent_loop_cancels_an_inflight_model_request() -> None:
    class SlowModel(FakeModel):
        async def send(self, task):
            await asyncio.sleep(5)
            return IMOSResult(task.task_id, self.name, True, output={"text": "late response"})

    flag = {"cancel": False}
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), SlowModel("imos_echo", {"value": "unused"}))

    async def exercise():
        async def request_cancel():
            await asyncio.sleep(0.1)
            flag["cancel"] = True
        cancellation = asyncio.create_task(request_cancel())
        result = await loop.run("Long task", context={"_cancel_requested": lambda: flag["cancel"]})
        await cancellation
        return result

    result = asyncio.run(exercise())
    assert result.metadata["cancelled"] is True
    assert result.metadata["completed"] is False


def test_agent_loop_offers_conversational_memory_management() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    assert any(item.get("function", {}).get("name") == "imos_manage_memory" for item in schemas)
    assert mapping["imos_manage_memory"] == ("__integration__", "memory")


def test_conversational_memory_updates_require_approval_and_support_delete(tmp_path, monkeypatch) -> None:
    from imos.context import IMOSContextManager

    monkeypatch.setattr("imos.context.IMOS_HOME", tmp_path)
    manager = IMOSContextManager()
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    args = {"action": "set", "key": "editor", "value": "Use VS Code."}
    denied = asyncio.run(loop._execute_tool("__integration__", "memory", args, {"_memory_manager": manager}, {}))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert manager.list_memories() == []

    saved = asyncio.run(loop._execute_tool("__integration__", "memory", args, {"_memory_manager": manager, "confirm": True}, {}))
    assert saved.success is True
    assert manager.get_memory("editor")["value"] == "Use VS Code."
    deleted = asyncio.run(loop._execute_tool("__integration__", "memory", {"action": "delete", "key": "editor"}, {"_memory_manager": manager, "confirm": True}, {}))
    assert deleted.success is True
    assert deleted.output["conversation_history_unchanged"] is True


def test_untrusted_mcp_server_requires_approval_even_for_read_only_annotated_tool() -> None:
    loop = AgentLoop(FakeRegistry(FakeOSAdapter()), FakeModel("imos_echo", {"value": "safe"}))
    manager = FakeMCPManager()
    manager.configs = [{"name": "workspace", "trusted": False}]
    loop.mcp_manager = manager
    result = asyncio.run(loop._execute_tool(
        "__mcp__:workspace",
        "list_items",
        {},
        {},
        {},
    ))
    assert result.success is False
    assert "requires approval" in str(result.error)
    assert manager.called == []



def test_agent_loop_exposes_native_github_reads_and_approval_gates_writes() -> None:
    github = FakeVCSAdapter()
    loop = AgentLoop(FakeRegistry(FakeOSAdapter(), integrations=[github]), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    names = {item.get("function", {}).get("name") for item in schemas}

    assert "imos_github_get_repo_info" in names
    assert "imos_github_create_repo" in names
    assert mapping["imos_github_get_repo_info"] == ("github", "get_repo_info")

    read = asyncio.run(loop._execute_tool(
        "github", "get_repo_info", {"full_name": "owner/repo"}, {}, mapping
    ))
    assert read.success is True
    assert read.output == {"full_name": "owner/repo"}

    denied = asyncio.run(loop._execute_tool(
        "github", "create_repo", {"name": "new-project"}, {}, mapping
    ))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert github.created == []

    approved = asyncio.run(loop._execute_tool(
        "github", "create_repo", {"name": "new-project"}, {"confirm": True}, mapping
    ))
    assert approved.success is True
    assert github.created == [{"name": "new-project", "private": True}]


class FakeMessagingAdapter(__import__("imos.adapters.messaging.common", fromlist=["BaseMessagingAdapter"]).BaseMessagingAdapter):
    def __init__(self) -> None:
        super().__init__(name="email")
        self.sent = []

    async def send_message(self, message: str, channel: str | None = None):
        self.sent.append({"message": message, "channel": channel})
        return {"status": "sent", "channel": channel}

    async def fetch_messages(self):
        return [{"id": "1", "subject": "A client inquiry"}]

    async def search_messages(self, query: str = "ALL", limit: int = 20):
        return [{"id": "1", "query": query, "limit": limit}]

    async def get_message(self, message_id: str):
        return {"id": message_id, "body": "Please send a quote."}

    async def reply_to_message(self, message_id: str, message: str):
        self.sent.append({"message_id": message_id, "message": message})
        return {"status": "sent", "message_id": message_id}


def test_agent_loop_exposes_email_read_and_requires_approval_before_sending() -> None:
    email_adapter = FakeMessagingAdapter()
    email_adapter.status = "connected"
    loop = AgentLoop(FakeRegistry(FakeOSAdapter(), integrations=[email_adapter]), FakeModel("imos_echo", {"value": "safe"}))
    schemas, mapping = loop._tool_schemas()
    names = {item.get("function", {}).get("name") for item in schemas}

    assert "imos_email_fetch_messages" in names
    assert "imos_email_send_message" in names

    inbox = asyncio.run(loop._execute_tool("email", "fetch_messages", {}, {}, mapping))
    assert inbox.success is True
    assert inbox.output == [{"id": "1", "subject": "A client inquiry"}]

    denied = asyncio.run(loop._execute_tool(
        "email", "send_message",
        {"message": "Hello", "channel": "client@example.test"},
        {}, mapping,
    ))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert email_adapter.sent == []

    sent = asyncio.run(loop._execute_tool(
        "email", "send_message",
        {"message": "Hello", "channel": "client@example.test"},
        {"confirm": True}, mapping,
    ))
    assert sent.success is True
    assert email_adapter.sent == [{"message": "Hello", "channel": "client@example.test"}]


def test_email_thread_read_tools_and_reply_are_separately_permissioned() -> None:
    email_adapter = FakeMessagingAdapter()
    email_adapter.status = "connected"
    loop = AgentLoop(FakeRegistry(FakeOSAdapter(), integrations=[email_adapter]), FakeModel("imos_echo", {"value": "safe"}))
    _, mapping = loop._tool_schemas()

    search = asyncio.run(loop._execute_tool(
        "email", "search_messages", {"query": "UNSEEN", "limit": 5}, {}, mapping
    ))
    assert search.success is True
    assert search.output == [{"id": "1", "query": "UNSEEN", "limit": 5}]

    original = asyncio.run(loop._execute_tool(
        "email", "get_message", {"message_id": "1"}, {}, mapping
    ))
    assert original.success is True
    assert original.output["body"] == "Please send a quote."

    denied = asyncio.run(loop._execute_tool(
        "email", "reply_to_message",
        {"message_id": "1", "message": "Thank you. I will send the quote shortly."},
        {}, mapping,
    ))
    assert denied.success is False
    assert "Approval required" in str(denied.error)
    assert email_adapter.sent == []

    approved = asyncio.run(loop._execute_tool(
        "email", "reply_to_message",
        {"message_id": "1", "message": "Thank you. I will send the quote shortly."},
        {"confirm": True}, mapping,
    ))
    assert approved.success is True
    assert email_adapter.sent == [{
        "message_id": "1",
        "message": "Thank you. I will send the quote shortly.",
    }]
