# Troubleshooting

## Model connection fails

- Check `imos model list`.
- Verify the model ID and endpoint.
- Confirm the environment variable named by `--api-key-env` is set, or check the OS keychain.
- Run `imos model test NAME`.
- Confirm the provider supports tool calling for agentic work.

## Local model server fails

- Confirm Ollama, LM Studio or vLLM is running.
- Check the configured base URL and model ID.
- Ensure the endpoint implements the expected OpenAI-compatible chat-completions protocol.

## MCP server does not connect

- Run `imos mcp list` and `imos mcp test NAME`.
- Verify the executable is installed and available on PATH.
- Check the server's required arguments, working directory and environment-variable mappings.
- For HTTP, verify the URL and authentication header environment variable.
- Review the server's own stderr/log output.

## Browser attachment fails

- Confirm Chromium was launched with remote debugging enabled.
- Confirm the endpoint is local, usually `http://127.0.0.1:9222`.
- CDP attachment is Chromium-only and rejects non-loopback hosts.
- If attachment is unavailable, use the managed Playwright browser.

## External agent is unavailable

- Run `imos agents test NAME`.
- Confirm the CLI executable is installed and on PATH.
- Check the configured workspace and exact arguments for that CLI version.

## Task was interrupted

- Run `imos tasks list` and `imos tasks show TASK_ID`.
- Resume with `imos tasks resume TASK_ID`.
- IMOS will inspect live state before continuing; it does not blindly replay prior side effects.

## Desktop interaction unavailable

Screen capture and keyboard/mouse input depend on OS permissions, an interactive display session, installed dependencies and hardware. Hosted CI cannot validate the physical desktop.
