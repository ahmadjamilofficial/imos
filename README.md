# IMOS

**Intelligent Machine Operating System** — a persistent, model-directed desktop and development agent. IMOS connects a tool-calling model to local files, shell commands, process inspection, desktop controls, and a Playwright-managed browser through one approval-aware runtime.

The model chooses its next action from the user's goal and the results of previous actions. Not every model or provider supports tool calling; use a supported tool-calling model adapter for the full agent loop.

## Requirements

- Python 3.11
- Windows, macOS, or Linux (desktop-control features depend on the OS and active display session)
- An API key for a supported tool-calling model provider, or a compatible local model server
- Chromium for browser automation

## Install

Use the maintained platform installer for normal use:

### Windows PowerShell

```powershell
$installer = Join-Path $env:TEMP "imos-install.ps1"
Invoke-WebRequest "https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.ps1" -OutFile $installer
powershell -NoProfile -ExecutionPolicy Bypass -File $installer
```

### macOS / Linux

```bash
curl -fsSL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.sh -o imos-install.sh
bash imos-install.sh
```

### Install from source (developers)

### Install from source (developers)

```bash
git clone https://github.com/ahmadjamilofficial/imos.git
cd imos
python -m venv .venv
# Windows PowerShell: .venv\Scripts\Activate.ps1
# macOS / Linux: source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
python -m playwright install chromium
imos init
```

See [the installation guide](docs/installation.md) for platform-specific options and verification.
## First run

Run the setup wizard:

```bash
imos init
```

Add a model connection (the CLI prompts for cloud API keys using hidden input):

```bash
imos model add primary --provider openai --model gpt-4o --default
imos model test primary
```

You can also use supported Anthropic, Groq, OpenRouter, DeepSeek, Gemini-compatible, Ollama, LM Studio, vLLM and custom OpenAI-compatible endpoints.

Start an interactive session or execute a one-shot task:

```bash
imos
imos run "Inspect this project and summarize its architecture" --session my-project
imos chat --session my-project
```

## User documentation

**[Complete IMOS CLI user guide](docs/cli-reference.md)** — installation, every command group, model setup, chat and task execution, sessions, connectors, external agents, MCP, browser attachment, skills, memory, context import/export/handoff, startup automation, wake service, dashboard, diagnostics, troubleshooting and uninstall.

## Additional technical documentation

- [Agentic runtime](docs/agentic-runtime.md) — execution model, approvals, task journal, cancellation and recovery.
- [Model providers](docs/api-providers.md) — cloud and local model setup.
- [Configuration](docs/configuration.md) — local state, settings and credential locations.
- [MCP integration](docs/mcp-integration.md) — stdio and Streamable HTTP servers, tool discovery and permissions.
- [Browser integration](docs/browser-integration.md) — managed browser and local Chromium CDP attachment.
- [External agent development](docs/agent-development.md) — adapter and delegation architecture.
- [Memory architecture](docs/memory-architecture.md) — session context and saved memories.
- [Skills](docs/skills.md) — installing and reviewing local skills.
- [Security](docs/security.md) — credentials, approvals and untrusted integrations.
- [Gateway security](docs/gateway-security.md) — session authentication, paired-node tokens and request limits.
- [Dynamic voice](docs/voice.md) — ElevenLabs dashboard voice configuration and troubleshooting.
- [Troubleshooting](docs/troubleshooting.md) — model, MCP, browser and desktop diagnostics.
- [Development](docs/development.md) — tests, packaging and engineering workflow.
- [Architecture notes](IMOS_README.md).

## Browser and desktop behavior

The managed browser uses its own Playwright-controlled Chromium instance and runs headless by default. Existing browser-profile attachment is a separate, opt-in local Chromium CDP integration; see the [browser guide](docs/browser-integration.md).

Desktop input and screenshots require an interactive local desktop session and the relevant OS permissions. CI can test adapter and orchestration code, but cannot certify interaction with your physical desktop.

## Safety and permissions

The model cannot approve its own consequential actions. IMOS can request separate user approval for sensitive operations such as deleting or overwriting files, reading credential-like files, submitting browser forms, uploads and consequential desktop input. Review each requested capability and target before approving it.

Do not commit API keys, browser state, session data or local runtime files. Use the hidden credential prompts or environment-variable references. Rotate any credential that may have been exposed.
