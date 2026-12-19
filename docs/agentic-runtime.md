# IMOS agentic runtime

## Current execution path

When a supported tool-calling model is configured, `IMOSOrchestrator` routes the request through `AgentLoop`. The model chooses its next action from the current conversation and real tool results. It is not required to produce a fixed JSON task graph or follow a predetermined action sequence.

The loop currently exposes:
- Local operating-system capabilities from `OsControlAdapter`, including file operations, shell commands, process inspection/launch, system information, desktop keyboard/mouse input, screenshots, and selected system-management operations.
- Local browser capabilities from `BrowserAdapter`, including navigation, page inspection, clicks, form filling, screenshots, downloads, and uploads.
- Explicit native tools from connected VCS adapters: repository/file/branch/commit/issue/PR inspection and selected write operations. Repository writes, merges, workflow dispatches, and other state-changing GitHub actions require separate user approval. Repository deletion is not exposed as an agent tool.
- Explicit native tools from connected messaging adapters: inbox search, individual email reads, message retrieval, direct sends, and replies to an existing message. All outbound messages and replies require separate user approval. The email adapter uses configured IMAP/SMTP credentials and is not a full OAuth-backed Gmail integration.
- Additional third-party tools discovered through configured MCP servers, subject to MCP trust annotations and approval checks.
- Recent user/assistant messages from the current IMOS session.

Only an explicit allowlist of VCS and messaging methods is exposed. Other adapter methods are not automatically callable merely because an adapter is installed. Payment and general Google Workspace operations are not included in this native allowlist; connect them through a separately reviewed MCP server until dedicated implementations and approval policies are added.

The model can call tools over multiple turns, inspect the returned result, change approach, and produce a natural-language completion response. The loop stops after 24 model turns and reports that the goal is incomplete rather than claiming success.

## Tool-calling model adapters

The dynamic agent loop is enabled for the currently implemented tool-call paths:
- OpenAI
- Groq
- Anthropic
- OpenAI-compatible adapters: DeepSeek, OpenRouter, Mistral, xAI Grok, and LM Studio

Other model adapters are not silently routed through the fixed-plan planner. IMOS returns a clear unsupported-provider result unless a caller explicitly opts into the legacy planner with `context["allow_legacy_router"] = True`. A provider being able to return text does not automatically mean it can run the agentic tool loop.

## Model connection setup

The first-run wizard (`imos init`) includes model selection and a custom model path. Additional models can be managed later with the `imos model` command group:

- `imos model add NAME --provider PROVIDER --model MODEL` adds a model connection.
- `imos model list` lists configured model profiles and whether credentials are available (never prints credential values).
- `imos model test NAME` attempts a real provider connection.
- `imos model use NAME` changes the default reasoning and synthesis model.
- `imos model remove NAME` removes a profile and attempts to remove its OS-keychain secret.

Presets include OpenAI, Anthropic, Groq, OpenRouter, DeepSeek, Mistral, Together AI, Fireworks AI, Gemini's OpenAI-compatible API, Ollama, LM Studio, vLLM, and arbitrary OpenAI-compatible servers. Providers using the OpenAI-compatible protocol share one dynamically configured adapter; this does not imply support for proprietary APIs that do not implement that protocol. Native Anthropic, OpenAI, and Groq adapters retain their provider-specific request formats.

API keys are stored in the operating-system credential store when available. For headless systems, set the generated environment variable (for example `IMOS_MODEL_PRIMARY_API_KEY`) and pass its name using `--api-key-env`. Secret values are not written into IMOS connection YAML. Installations without an accessible keychain should use environment variables. A successful configuration is not proof of connectivity; run `imos model test NAME` to verify the endpoint and credentials.

## Persistent startup automation\n\nThe OS tool surface and CLI can create, list, and remove user-level startup entries. The implementation uses the Windows Startup folder, macOS LaunchAgents, or Linux XDG autostart; no administrator-level service is silently installed. Startup changes require explicit approval in the agent loop and an interactive confirmation in the CLI. See [startup automation](startup-automation.md).\n\n## Approval boundaries

The model cannot approve its own actions. In the interactive CLI, high-impact requests and sensitive tool calls trigger a separate `click.confirm` prompt; non-interactive callers must supply an explicit trusted approval context. Examples include deleting files, terminating processes, changing registry/environment settings, power management, destructive shell commands, overwriting existing files, reading credential-like files, reading clipboard/environment/registry values, consequential desktop clicks/Enter presses, browser form submission, file upload, and replaying browser actions.

If approval is absent, the tool returns an approval-required result and performs no action. Do not remove these checks to make the assistant appear more autonomous.

## Browser and desktop notes

The browser adapter launches its own Playwright-managed Chromium instance by default. It can also attach to a user-authorized Chromium CDP endpoint on loopback using `imos browser attach --cdp-url http://127.0.0.1:9222`; it reuses the first available browser context and does not close the user's browser on disconnect. This requires the browser to have been launched with local remote debugging enabled. See [browser integration](browser-integration.md). CDP is highly privileged and must never be exposed to untrusted networks. Browser cookies and arbitrary page JavaScript execution are not exposed to the model tool list. Screenshots are passed back to vision-capable models when the selected model supports images.

Desktop keyboard/mouse and screenshot support depend on the local operating system, permissions, display session, and installed dependencies. Headless CI can validate the orchestration logic but cannot prove that Windows desktop interaction works on a user's machine.

## Validation

The Linux GitHub Actions workflow installs the project and declared requirements, compiles the runtime packages, checks the CLI help output, builds a wheel, installs that wheel, verifies the installed `imos` and `connect` entrypoints, and runs the complete repository test suite:

```bash
python -m compileall -q imos gateway_runtime core
python -m imos.cli --help
python -m pip wheel . --no-deps --wheel-dir dist
python -m pip install --no-deps --force-reinstall dist/*.whl
imos --help
connect --help
python -m pytest -q
```

A separate Windows GitHub Actions workflow installs Chromium and runs native Windows smoke tests for process inspection, a harmless shell command, a complete model-tool-call round trip through the Windows OS adapter, and multi-step browser navigation, text extraction, and screenshot feedback.

CI verifies code paths in hosted runners. It cannot validate the user's own API credentials, local policy prompts, physical keyboard/mouse interaction, display permissions, audio devices, or applications installed on their machine. Those require the local acceptance checklist below.


## MCP integration

IMOS exposes MCP over stdio for IDE clients and a basic JSON-RPC HTTP endpoint at `/mcp` when started with `--http`. The server advertises tool input schemas, negotiates supported protocol versions, handles initialization notifications, and returns JSON-RPC errors for unknown methods or invalid parameters.

The MCP tool surface is intentionally narrower than the local agent loop. It does not expose external messaging or Git commits, refuses overwrites, credential-like file reads/writes, and blocks recognized destructive shell commands, Git write operations, and software installation. The HTTP endpoint is a basic request/response transport; stdio is the primary integration path configured for Cursor and Windsurf.


## Canonical entrypoints

The default `imos` command, the `connect` and `connectai` console aliases, and `python connect.py` now launch the same `IMOSSessionRuntime` and `IMOSOrchestrator` path. The previous monolithic assistant remains in the source tree for reference but is not used by the standard launchers.


The model can also configure model profiles and MCP server entries conversationally using `imos_manage_model_connection` and `imos_manage_mcp_server`. Listing is read-only; add/use/remove operations require explicit user approval. Model credentials are referenced by environment-variable name only, and new profiles become available on the next agent turn. MCP stdio commands are started only after a user-approved server configuration is saved.\n\n## MCP client connections

In addition to exposing IMOS as an MCP server, IMOS can act as an MCP client. The client supports stdio and Streamable HTTP transports, discovers server tools/resources/prompts, passes discovered tool schemas to the model, validates arguments using JSON Schema, invokes tools, and returns actual MCP results to the agent. Manage connections with `imos mcp add/list/test/tools/remove`. See [MCP integration](mcp-integration.md) for setup and security details. Connections currently live for an agent turn; pooled sessions and reconnect/backoff remain future work.

## Durable task journal

Each session turn now receives a task ID stored in a local SQLite journal under the IMOS state directory. The journal stores a prompt hash rather than copying the raw prompt, compact progress summaries, status, timestamps, and a small result summary. Stale running tasks are marked interrupted when the runtime starts. Use `imos tasks list`, `imos tasks show TASK_ID`, `imos tasks cancel TASK_ID`, and `imos tasks resume TASK_ID` to inspect, cooperatively cancel, or resume an incomplete task. Cancellation is checked at agent checkpoints and does not forcibly terminate a currently executing native operation. Resumption creates a linked task record and instructs the agent to inspect live state before repeating any earlier operation; it does not replay recorded side effects automatically.

## Specialist delegation

When a second model adapter is configured, the primary agent may delegate a focused analysis or review to that model. Delegates are analysis-only: they receive a bounded task and cannot call local tools, modify files, or claim to have executed actions. Their findings return to the primary agent, and the session runtime records a child session only for actual delegated model work—not for ordinary shell, file, or browser tool calls.\n\nThe model can also manage user-approved memories conversationally with `imos_manage_memory`; reads are available directly, while writes and deletes require approval.\n\nThe model can also configure external agent CLI profiles conversationally with `imos_manage_external_agent`. These profiles are untrusted by default and require per-task approval; only the explicit CLI `--trusted` option opts out.\n\nConfigured external agent CLIs can also be registered with `imos agents add NAME --command EXECUTABLE --arg ARG ... --workspace PATH`. The model can delegate a concrete task through `imos_delegate_agent`; the adapter launches the configured executable directly (never through a shell), captures stdout/stderr, applies a timeout, and returns the actual exit code. Delegation requires per-task approval by default because the external agent may modify files or execute commands. The explicit `--trusted` opt-in disables that per-task prompt for the selected agent. Manage these profiles with `imos agents list/test/remove`. Claude Code and Cursor CLI can be configured when their official CLI is installed, but their exact CLI arguments and authentication remain user-managed.


## Session continuity and recovery

IMOS passes recent user/assistant history into each agent turn. During execution it records compact, redacted progress summaries rather than full tool outputs, so a later turn can see which actions succeeded or failed without persisting arbitrary file contents or command output. If a session remains marked as running for more than ten minutes, reopening it marks it interrupted and adds a note to recheck the live state before continuing. Reopening a named session with `imos chat --session <name>` lets the agent continue from that recorded context; it must inspect current state instead of blindly replaying prior side effects.


The Windows workflow runs native smoke tests for process inspection, a harmless shell command, a complete model-tool-call round trip through the real Windows OS adapter, and a headless Playwright browser session. It does not simulate mouse clicks or type into a real desktop, so those device-dependent capabilities still need an interactive test on the target machine.


The CLI's `--adapters`/model selection is honored when it identifies a configured model adapter. `--beast` enables broader multi-model analysis: the primary agent can request independent reviews from selected alternate models, while remaining responsible for validating their findings and executing the work.



## Local acceptance checklist

Run these checks on the target computer after installation:

1. Run `imos self-test` and confirm every reported check passes. Investigate any missing optional adapter separately.
2. Configure a supported model using `imos adapters add model <name> --provider <provider> --model <model>`, then run `imos adapters test <name>`.
3. Run `imos run "Explain the current workspace structure without changing files"` and verify that the agent inspects real files and reports accurate results.
4. Ask the agent to create a small, harmless text file in a temporary project folder, then verify the file contents yourself.
5. Start a harmless local HTTP server and ask the agent to open its local page in the managed browser, inspect the page, and capture a screenshot.
6. In an interactive desktop session, test screenshot observation and a harmless keyboard/mouse action on a blank test application. Confirm that the separate approval prompt appears for consequential input.
7. Verify that a denied action does not run, and inspect the audit log for the recorded approval decision.
8. Restart IMOS and reopen the named session. Confirm that it restores conversational context but rechecks current machine state rather than blindly replaying previous actions.

Do not use a production account, real customer data, or valuable files for acceptance tests. Never disable approval checks to make a test pass.


For connection setup, credential handling, supported Gmail/GitHub actions, and approval behavior, see [Native integrations](native-integrations.md).


## Dashboard and CLI runtime

The CLI and dashboard chat now share `imos.runtime_factory.build_runtime` and the same `IMOSOrchestrator` / `AgentLoop` / `IMOSSessionRuntime` architecture. The Flask process owns a persistent asyncio event-loop thread so browser requests do not create a fresh event loop around adapters on every turn. Dashboard chat sessions, task records, cancellation requests and tool approvals use the canonical session runtime and SQLite task journal.

The dashboard exposes pending consequential actions through an approval dock. The user must approve or deny each action; the callback fails closed after its timeout. Approval arguments are redacted before being displayed.

This is a scoped convergence: the dashboard's chat, sessions, task journal and approval path use the canonical AgentLoop. Legacy dashboard utilities such as the standalone terminal, process monitor and some system panels still use their existing service classes. They are not yet all backed by the same adapter registry.

## Dynamic voice output

The dashboard's speech output is generated by ElevenLabs on the server and returned as an `audio/mpeg` response. Account voices are fetched dynamically; the UI does not use browser `speechSynthesis` or a generic system voice for output. The API key is stored through the OS keyring when available, with a local `.env` fallback. Browser SpeechRecognition remains the primary speech-input path where supported. See [dynamic voice setup](voice.md).
