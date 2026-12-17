# IMOS agentic runtime

## Current execution path

When a supported tool-calling model is configured, `IMOSOrchestrator` routes the request through `AgentLoop`. The model chooses its next action from the current conversation and real tool results. It is not required to produce a fixed JSON task graph or follow a predetermined action sequence.

The loop currently exposes:
- Local operating-system capabilities from `OsControlAdapter`, including file operations, shell commands, process inspection/launch, system information, desktop keyboard/mouse input, screenshots, and selected system-management operations.
- Local browser capabilities from `BrowserAdapter`, including navigation, page inspection, clicks, form filling, screenshots, downloads, and uploads.
- Recent user/assistant messages from the current IMOS session.

The model can call tools over multiple turns, inspect the returned result, change approach, and produce a natural-language completion response. The loop stops after 24 model turns and reports that the goal is incomplete rather than claiming success.

## Tool-calling model adapters

The dynamic agent loop is enabled for the currently implemented tool-call paths:
- OpenAI
- Groq
- Anthropic
- OpenAI-compatible adapters: DeepSeek, OpenRouter, Mistral, xAI Grok, and LM Studio

Other model adapters are not silently routed through the fixed-plan planner. IMOS returns a clear unsupported-provider result unless a caller explicitly opts into the legacy planner with `context["allow_legacy_router"] = True`. A provider being able to return text does not automatically mean it can run the agentic tool loop.

## Approval boundaries

The model cannot approve its own actions. In the interactive CLI, high-impact requests and sensitive tool calls trigger a separate `click.confirm` prompt; non-interactive callers must supply an explicit trusted approval context. Examples include deleting files, terminating processes, changing registry/environment settings, power management, destructive shell commands, overwriting existing files, reading credential-like files, reading clipboard/environment/registry values, consequential desktop clicks/Enter presses, browser form submission, file upload, and replaying browser actions.

If approval is absent, the tool returns an approval-required result and performs no action. Do not remove these checks to make the assistant appear more autonomous.

## Browser and desktop notes

The browser adapter launches its own Playwright-managed Chromium instance (headless by default; set `HEADLESS=false` in its adapter config to make that window visible). It does not attach to an already-open Chrome or Edge profile. Browser cookies and arbitrary page JavaScript execution are not exposed to the model tool list. Screenshots are passed back to vision-capable models when the selected model supports images.

Desktop keyboard/mouse and screenshot support depend on the local operating system, permissions, display session, and installed dependencies. Headless CI can validate the orchestration logic but cannot prove that Windows desktop interaction works on a user's machine.

## Validation

The GitHub Actions workflow installs `requirements.txt` and runs:

```bash
python -m pytest -q test_gateway_runtime.py tests/test_imos_safety.py tests/test_agent_loop.py
```

The suite covers gateway behavior, destructive-action approval, model-directed tool execution, session context, desktop tool schemas, and browser capability discovery. A passing CI run is not a substitute for a live test on the target Windows machine with a configured model key.


## MCP integration

IMOS exposes MCP over stdio for IDE clients and a basic JSON-RPC HTTP endpoint at `/mcp` when started with `--http`. The server advertises tool input schemas, negotiates supported protocol versions, handles initialization notifications, and returns JSON-RPC errors for unknown methods or invalid parameters.

The MCP tool surface is intentionally narrower than the local agent loop. It does not expose external messaging or Git commits, refuses overwrites, credential-like file reads/writes, and blocks recognized destructive shell commands, Git write operations, and software installation. The HTTP endpoint is a basic request/response transport; stdio is the primary integration path configured for Cursor and Windsurf.


## Canonical entrypoints

The default `imos` command, the `connect` and `connectai` console aliases, and `python connect.py` now launch the same `IMOSSessionRuntime` and `IMOSOrchestrator` path. The previous monolithic assistant remains in the source tree for reference but is not used by the standard launchers.


## Specialist delegation

When a second model adapter is configured, the primary agent may delegate a focused analysis or review to that model. Delegates are analysis-only: they receive a bounded task and cannot call local tools, modify files, or claim to have executed actions. Their findings return to the primary agent, and the session runtime records a child session only for actual delegated model work—not for ordinary shell, file, or browser tool calls.


## Session continuity and recovery

IMOS passes recent user/assistant history into each agent turn. During execution it records compact, redacted progress summaries rather than full tool outputs, so a later turn can see which actions succeeded or failed without persisting arbitrary file contents or command output. If a session remains marked as running for more than ten minutes, reopening it marks it interrupted and adds a note to recheck the live state before continuing. Reopening a named session with `imos chat --session <name>` lets the agent continue from that recorded context; it must inspect current state instead of blindly replaying prior side effects.


The Windows workflow runs native smoke tests for process inspection, a harmless shell command, a complete model-tool-call round trip through the real Windows OS adapter, and a headless Playwright browser session. It does not simulate mouse clicks or type into a real desktop, so those device-dependent capabilities still need an interactive test on the target machine.


The CLI's `--adapters`/model selection is honored when it identifies a configured model adapter. `--beast` enables broader multi-model analysis: the primary agent can request independent reviews from selected alternate models, while remaining responsible for validating their findings and executing the work.
