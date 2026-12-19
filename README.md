# IMOS

**Intelligent Machine Operating System** — a persistent, model-directed desktop and development agent. IMOS connects a tool-calling model to local files, shell commands, process inspection, desktop controls, and a Playwright-managed browser through one approval-aware runtime.

The model chooses its next action from the user's goal and the results of previous actions. IMOS does not promise that every model or provider supports tool calling: use a supported tool-calling model adapter for the full agent loop.

## Requirements

- Python 3.11
- Windows, macOS, or Linux (desktop-control features depend on the OS and active display session)
- An API key for a supported tool-calling model provider
- Chromium for browser automation

## Install from source

```bash
git clone https://github.com/ahmadjamilofficial/imos.git
cd imos
python -m pip install -e .
python -m playwright install chromium
```

On Linux, Playwright may also require its system browser libraries. See the [Playwright installation guide](https://playwright.dev/python/docs/browsers#install-system-dependencies).

## First run

Start the setup wizard:

```bash
imos init
```

Or add a model adapter directly. This prompts for the API key with hidden input; avoid putting secrets directly in command-line arguments:

```bash
imos adapters add model openai --provider openai --model gpt-4o
imos adapters test openai
```

You can also inspect supported connectors and configured adapters:

```bash
imos connect
imos adapters list
imos models
imos self-test
```

Manage multiple cloud or local models without changing the application code:

```bash
imos model add primary --provider openai --model gpt-4o --default
imos model add local-qwen --provider ollama --model qwen2.5 --base-url http://localhost:11434/v1
imos model add my-server --provider custom --model my-model --base-url http://localhost:8000/v1
imos model list
imos model test primary
imos model use local-qwen
```

Supported presets include OpenAI, Anthropic, Groq, OpenRouter, DeepSeek, Mistral, Together AI, Fireworks AI, Gemini's OpenAI-compatible endpoint, Ollama, LM Studio, vLLM, and custom OpenAI-compatible servers. Credentials entered interactively are stored through the operating-system keychain; alternatively, provide an environment-variable name with `--api-key-env`. Do not put secrets in command-line arguments.

Start an interactive session:

```bash
imos
```

Or run a single goal and keep its named session:

```bash
imos run "Create a small FastAPI app with a health endpoint and test it" --session my-project
imos chat --session my-project
```

Enable specialist model analysis when additional model adapters are configured:

```bash
imos chat --session my-project --beast
```

## Browser and desktop behavior

The browser adapter launches its own Playwright-managed Chromium instance. It runs headless by default; set `HEADLESS=false` in the browser adapter configuration to display the browser window. It does not attach to an already-open Chrome or Edge profile.

Desktop input and screenshots require an interactive local desktop session and the relevant OS permissions. GitHub Actions can test the adapter and orchestration code, but cannot certify interaction with your physical desktop.

## Safety and permissions

The model cannot approve its own consequential actions. IMOS asks for separate user approval for sensitive operations such as deleting or overwriting files, destructive shell commands, reading credential-like files, submitting browser forms, uploads, and consequential desktop input. Keep these checks enabled.

Do not commit API keys, browser state, session data, or local runtime files. Store credentials only in local configuration or environment variables and rotate any credential that may have been exposed.

## Documentation

- [Agentic runtime, supported providers, approvals, MCP, and session recovery](docs/agentic-runtime.md)
- [Dynamic ElevenLabs voice setup and API](docs/voice.md)
- [Dynamic ElevenLabs voice setup and API](docs/voice.md)
- [Architecture and integration notes](IMOS_README.md)
- [CI workflow](.github/workflows/ci.yml)
- [Windows smoke workflow](.github/workflows/windows-smoke.yml)


## Integrations

- [MCP client integration](docs/mcp-integration.md) — stdio and Streamable HTTP servers, dynamic tool discovery, schema validation and permissions.
- [Agentic runtime](docs/agentic-runtime.md) — model-driven execution, task persistence, cancellation and recovery.\n- [Browser integration](docs/browser-integration.md) — opt-in local Chromium CDP attachment and tab control.\n- [External agent integrations](docs/agentic-runtime.md#specialist-delegation) — configure and delegate to supported agent CLIs.\n- [Startup automation](docs/startup-automation.md) — reversible user-level app startup on Windows, macOS and Linux.
- [Installation](docs/installation.md) — source setup and first run.
- [Configuration](docs/configuration.md) — state locations, models and integration profiles.
- [API providers](docs/api-providers.md) — cloud, local and compatible model setup.
- [Agent development](docs/agent-development.md) — adapter and delegation architecture.
- [CLI reference](docs/cli-reference.md) — command groups and intended use.
- [Memory architecture](docs/memory-architecture.md) — user memories, session context and task journal.
- [Security](docs/security.md) — credentials, permissions and untrusted integrations.
- [Troubleshooting](docs/troubleshooting.md) — model, MCP, browser and desktop diagnostics.
- [Dynamic voice](docs/voice.md) — account voice discovery, generated speech, API-key storage and troubleshooting.
- [Dynamic voice](docs/voice.md) — account voice discovery, generated speech, API-key storage and troubleshooting.
- [Development](docs/development.md) — tests, packaging and engineering workflow.
