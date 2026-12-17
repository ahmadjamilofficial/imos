# Agent development

## Agent loop

`imos.agent_loop.AgentLoop` exposes live OS, browser, external MCP, alternate-model and configured external-agent capabilities to a tool-calling model. The model selects the next action based on the conversation and real tool results.

## Add a local adapter

1. Implement an `IMOSAdapter` subclass.
2. Declare a narrow `adapter_type` and explicit capabilities.
3. Implement `connect`, `disconnect`, `health_check`, `get_capabilities` and `send`.
4. Add registry discovery/configuration where needed.
5. Ensure side effects have approval gates.
6. Add unit tests and a real integration test where feasible.

## External CLI agents

`CliAgentAdapter` runs a configured executable using `asyncio.create_subprocess_exec`, not a shell. It applies a timeout, captures output, and returns the actual process exit code. Profiles are added with `imos agents add`. They require approval unless explicitly trusted. Environment secrets are not inherited wholesale; map only the required variables with repeated `--env CHILD_NAME=EXISTING_ENV_VAR` options.

## Delegation principles

- Delegate a focused subtask with a clear output.
- The primary agent remains responsible for verification.
- Do not treat a delegate's claim as proof of file or deployment state.
- Do not pass credentials or sensitive data unless the user authorized that integration.
