<h1 align="center"><font color="#FF6A00">IMOS</font></h1>

<p align="center">
  <strong>The operating layer for AI work.</strong><br/>
  One persistent runtime for models, tools, code, browsers, and your local machine.
</p>

<p align="center">
  <a href="https://imos-ai.vercel.app/docs">Documentation</a> ·
  <a href="docs/installation.md">Installation</a> ·
  <a href="docs/cli-reference.md">CLI reference</a> ·
  <a href="ARCHITECTURE.md">Architecture</a>
</p>

IMOS (Intelligent Machine Operating System) is a persistent, model-directed desktop and development agent. It connects tool-calling models to local files, shell commands, process inspection, desktop controls, and a Playwright-managed browser through one approval-aware runtime.

Instead of treating AI as another isolated chat window, IMOS gives an agent a shared execution environment: it can inspect the current workspace, choose tools based on the task, observe real results, adapt its next action, and return a coherent outcome. Consequential operations remain subject to explicit user approval.

## Brand

IMOS uses a deliberately minimal visual identity: **orange** (`#FF6A00`) on **deep black** (`#080808`), supported by restrained neutral greys. Avoid rainbow gradients and unrelated accent colours.

## Why IMOS

AI work is fragmented across chat interfaces, editors, terminals, browsers, and automation tools. IMOS brings those capabilities into a persistent workflow with a common session and runtime.

- **One agent loop:** the model selects the next action from the goal and the results of previous tool calls.
- **Local-first execution:** work with files, processes, shell commands, and desktop capabilities on the machine where IMOS runs.
- **Browser automation:** use Playwright-managed Chromium or attach to an explicitly configured local Chromium debugging endpoint.
- **Model choice:** configure supported hosted providers and compatible local model servers.
- **Extensible tools:** connect MCP servers, local skills, and supported adapters.
- **Persistent context:** keep sessions, task records, memory, and context capsules available across work.
- **Visible control:** inspect task state and runtime status through the CLI and dashboard.
- **Approval boundaries:** the model cannot approve its own consequential actions.

## Capabilities

| Area | What IMOS provides |
|---|---|
| Agent runtime | Multi-turn tool-calling loop, tool-result feedback, task state, cancellation and eligible task recovery |
| Models | OpenAI, Anthropic, Groq, and supported OpenAI-compatible endpoints including DeepSeek, OpenRouter, Mistral, xAI, LM Studio, Ollama and vLLM |
| Local machine | File operations, shell execution, process inspection and launch, system information, and supported desktop input/screenshot operations |
| Browser | Playwright Chromium, navigation, page inspection, clicks, form filling, screenshots, downloads and uploads |
| MCP | Stdio and Streamable HTTP MCP server configuration and tool discovery |
| External agents | Register and delegate to separately installed agent CLIs |
| Skills | Install, inspect, trust, update, untrust and remove local Python skill handlers |
| Context | Sessions, conversation history, saved memory, context import/export and handoff |
| Operations | Runtime status, task inspection, audit information, startup automation and optional voice wake service |

Availability depends on the operating system, model/provider, installed dependencies, permissions, and configured credentials. A listed integration is not automatically connected or enabled.

## Install with a coding agent

Prefer delegating setup? Paste the prompt below into your coding agent (for example, an agent with terminal access). It instructs the agent to detect your OS, use the official installer, configure IMOS safely, and verify the result.

### Feed this to any AI coding agent

Copy the prompt below into an AI coding agent with terminal access.

```text
You are my coding agent. Install and prepare IMOS on this machine so I can use it from the terminal.

Official project: https://github.com/ahmadjamilofficial/imos
Official installation guide: https://github.com/ahmadjamilofficial/imos/blob/main/docs/installation.md

Work independently through the setup, first identifying the operating system, shell, CPU architecture, available Python version, and whether IMOS is already installed. Use only the official repository and its maintained installer. Do not guess commands or download installers from third-party sources.

1. Inspect the official installation instructions and the platform installer before executing it. Explain any unexpected permissions or system changes and ask me before using administrator privileges, changing system-wide settings, or removing/replacing an existing installation.
2. Install using the supported method for this machine:
   - Windows PowerShell: $p = Join-Path $env:TEMP 'imos-install.ps1'; try { Invoke-WebRequest -UseBasicParsing https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.ps1 -OutFile $p; & $p } finally { Remove-Item $p -Force -ErrorAction SilentlyContinue }
   - Windows Command Prompt (CMD): set "IMOS_INSTALLER=%TEMP%\imos-install-%RANDOM%.bat" && curl.exe -fL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.bat -o "%IMOS_INSTALLER%" && call "%IMOS_INSTALLER%"
   - macOS/Linux: curl -fsSL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.sh -o imos-install.sh && bash imos-install.sh
   If the current environment is non-interactive, use documented non-interactive options where available and do not start an interactive wizard that will hang.
3. Check that the required Python runtime is available (Python 3.10+), install the project dependencies, install the IMOS CLI, and install the Playwright Chromium runtime as documented by the installer. Do not install unrelated packages.
4. Preserve existing user configuration and credentials. Never overwrite an existing .env file, print secrets, commit credentials, or put API keys in shell history. Do not invent API keys or sign up for services.
5. Complete the first-run setup with `imos init` when interactive setup is available. Configure a model only if I provide a provider and credentials or a local model endpoint. If credentials are missing, leave model configuration pending and tell me exactly what is needed.
6. Ensure the `imos` command is available in a new terminal. If its user-level executable directory is not on PATH, explain the exact user-level PATH change needed; do not modify system-wide PATH without asking.
7. Verify the installation with `imos --help`, `imos self-test`, and `imos status`. Run only checks supported by the installed version. Diagnose and fix installation-related failures where safe, then rerun the failed checks.
8. Finish with a concise report: OS detected, installation location, IMOS version if available, checks passed/failed, any remaining setup (especially model credentials), and the command to launch IMOS.

Do not claim success unless the relevant commands actually completed successfully. If a step fails, show the real error and the log location, explain what remains, and do not hide or silently ignore the failure.
```

## Quick start

### Requirements

- Python 3.11 recommended.
- Windows, macOS, or Linux.
- Network access for installation and hosted model providers.
- An API key for a supported tool-calling model provider, or a compatible local model server.
- Playwright Chromium for managed browser automation. IMOS can install it during setup.

### Install on Windows

**PowerShell** — run this single line:

```powershell
$p = Join-Path $env:TEMP 'imos-install.ps1'
try {
    Invoke-WebRequest -UseBasicParsing https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.ps1 -OutFile $p
    & $p
} finally {
    Remove-Item $p -Force -ErrorAction SilentlyContinue
}
```

**Command Prompt (CMD)** — run this single line:

```cmd
set "IMOS_INSTALLER=%TEMP%\imos-install-%RANDOM%.bat" && curl.exe -fL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.bat -o "%IMOS_INSTALLER%" && call "%IMOS_INSTALLER%"
```

The CMD command downloads the official batch entry point to a unique temporary filename and runs the same maintained Windows installer. Both methods install the same IMOS CLI. Dependency installation now displays live pip output and download progress rather than hiding it behind a spinner.

### Install on macOS or Linux

```bash
curl -fsSL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.sh -o imos-install.sh
bash imos-install.sh
```

The maintained installers use the canonical repository under **ahmadjamilofficial/imos**. Windows installs under `%LOCALAPPDATA%\\IMOS` and creates a global `imos` launcher. macOS/Linux installs under `~/imos` and creates `~/.local/bin/imos`. On macOS/Linux, ensure `~/.local/bin` is on your PATH and open a new terminal after installation.

See the complete [installation guide](docs/installation.md) for source installation, verification, and platform notes.

### First run

Start the setup wizard:

```bash
imos init
```

Add and test a model connection (the CLI can prompt for the API key without echoing it):

```bash
imos model add primary --provider openai --model gpt-4o --default
imos model test primary
imos model list
```

Start an interactive session:

```bash
imos
```

Or run a single task:

```bash
imos run "Inspect this project and summarize its architecture without changing files."
```

Check the installation:

```bash
imos --help
imos self-test
imos status
```

## Model configuration

Add a provider profile using the provider preset and model identifier:

```bash
imos model add primary --provider openai --model gpt-4o --default
imos model add claude-main --provider anthropic --model claude-3-7-sonnet-latest
imos model add local-qwen --provider ollama --model qwen2.5 --base-url http://localhost:11434/v1
```

Other documented presets include Groq, OpenRouter, DeepSeek, Gemini-compatible, LM Studio, vLLM and custom OpenAI-compatible endpoints. Provider availability and model identifiers can change; use the model/provider documentation for the current configuration details.

Manage profiles:

```bash
imos model list
imos model test primary
imos model use primary
imos model remove local-qwen
```

For headless setups, use an environment variable as the credential source:

```bash
imos model add hosted-model --provider openai --model gpt-4o --api-key-env OPENAI_API_KEY
```

Prefer hidden interactive credential prompts or environment-variable references. Avoid putting secret values directly in command arguments, source files, or committed configuration.

## Everyday workflows

### Interactive work and sessions

```bash
imos
imos chat --session product-work
imos run "Review the API and identify likely reliability issues" --session api-review
imos sessions list
imos sessions history api-review
```

### Tasks and recovery

```bash
imos tasks list
imos tasks show TASK_ID
imos tasks cancel TASK_ID
imos tasks resume TASK_ID
```

Cancellation is cooperative and occurs at a safe checkpoint. Before resuming a task that interacted with an external service, inspect the original task and the external system; a resumed task is not a guarantee that an external side effect can safely be repeated.

### Adapters and connectors

Inspect available capabilities:

```bash
imos adapters list
imos tools
imos status
imos connect
```

Configure a catalogued service connector:

```bash
imos connect --add PROVIDER_ID
```

The provider ID must match the connector catalog. Configure the requested credentials and prerequisites, then test the integration. Catalog visibility alone does not mean a service is connected.

### MCP servers and IDE integration

Install supported editor MCP configuration files:

```bash
imos mcp install
```

Add a local stdio server:

```bash
imos mcp add filesystem \
  --transport stdio \
  --command npx \
  --arg -y \
  --arg @modelcontextprotocol/server-filesystem \
  --arg ./workspace
```

Add a Streamable HTTP server:

```bash
imos mcp add my-server --transport http --url https://example.com/mcp
imos mcp list
imos mcp test my-server
imos mcp tools
```

MCP servers and their tools should be reviewed before being trusted. By default, tools are subject to approval; the explicit `--trusted` option changes that trust boundary and should only be used for servers you control or have reviewed.

### Browser automation

IMOS can launch its own Playwright-managed Chromium instance. For an explicitly started local Chromium instance with remote debugging enabled, attach to its loopback CDP endpoint:

```bash
imos browser attach --cdp-url http://127.0.0.1:9222
imos browser tabs
imos browser detach
```

Treat a CDP endpoint as privileged access to the browser session. Do not expose it to a network or an untrusted process.

### External agents

External agent CLIs must be installed separately:

```bash
imos agents add claude-agent --command claude --workspace .
imos agents list
imos agents test claude-agent
```

IMOS can delegate to a configured executable; registering an agent does not install that external tool or grant it an account.

### Skills and context

```bash
imos skill list
imos skill install ./path/to/skill-directory
imos skill trust SKILL_NAME

imos context export --session project-alpha --out ./project-alpha.imos
imos context import ./project-alpha.imos
```

Inspect a skill's code and dependencies before trusting it. A trusted local skill runs with the privileges of the IMOS process; it is not automatically sandboxed.

## CLI command map

| Command group | Purpose |
|---|---|
| `imos init` | First-run setup |
| `imos run`, `imos chat`, `imos shell` | Execute tasks and interact with sessions |
| `imos model` | Add, list, test, select and remove model profiles |
| `imos adapters` | Inspect and manage adapter configuration |
| `imos connect` | Browse and configure service connectors |
| `imos tasks` | List, inspect, cancel and resume task records |
| `imos sessions` | List and inspect sessions and history |
| `imos memory` | Inspect and manage saved memory |
| `imos context` | Import, export and hand off context |
| `imos agents` | Configure external agent CLIs |
| `imos mcp` | Configure MCP servers and inspect tools |
| `imos browser` | Attach to and inspect a local Chromium session |
| `imos skill` | Manage local skills |
| `imos automation startup` | Manage user-level startup entries |
| `imos wake` | Manage the optional voice wake service |
| `imos status`, `imos self-test` | Runtime status and diagnostics |
| `imos uninstall` | Remove the installed package and launch helpers |

For all options and subcommands, see the [complete CLI reference](docs/cli-reference.md). Every command also supports contextual help, for example `imos model add --help`.

## Architecture

At runtime, a user goal enters the IMOS orchestrator. A supported tool-calling model selects an action, IMOS executes it through an available adapter, and the real tool result is returned to the model for the next decision. This continues until the model completes the task or the runtime reaches its configured turn boundary.

The current agent loop includes local operating-system capabilities, browser tools, an explicit allowlist of connected version-control and messaging operations, and tools discovered through configured MCP servers. Not every provider supports the same tool-calling path, and not every installed adapter is exposed to the agent.

The model cannot approve its own consequential operations. Depending on the tool and context, sensitive actions require a separate confirmation or trusted approval context.

## Repository layout

```text
imos/
├── imos/                 # CLI, orchestration and runtime
├── agents/               # Agent loop and delegation
├── browser/              # Browser integration
├── config/               # Configuration and provider presets
├── core/                 # Core runtime components
├── dashboard/            # Dashboard/runtime interface
├── gateway_runtime/      # Gateway and session runtime
├── memory/               # Context and memory components
├── skills/               # Built-in skills
├── static/               # Dashboard assets
├── tests/                # Automated tests
├── tools/                # Tool and adapter implementations
├── docs/                 # User and developer documentation
├── install.sh            # macOS/Linux installer
├── install.ps1           # Windows PowerShell installer
├── pyproject.toml        # Python packaging configuration
└── requirements.txt      # Runtime dependencies
```

## Development

Clone the canonical repository and install in editable mode:

```bash
git clone https://github.com/ahmadjamilofficial/imos.git
cd imos
python -m venv .venv
```

Activate the environment:

```bash
# Windows PowerShell
.venv\\Scripts\\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

Install dependencies and the package:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python -m pip install -e .
python -m playwright install chromium
imos init
```

Run local checks:

```bash
python -m compileall -q imos gateway_runtime core
python -m imos.cli --help
python -m pytest -q
python -m pip wheel . --no-deps --wheel-dir dist
```

See [development](docs/development.md) for the engineering workflow and CI notes.

## Security and trust

IMOS can access powerful local and connected capabilities. Treat the runtime as a privileged developer tool.

- Review the target and effect of every consequential approval.
- Do not trust unknown MCP servers, external agent executables, or skills.
- Do not expose local Chromium CDP endpoints.
- Keep API keys, browser profiles, session state, and local runtime data out of Git.
- Prefer OS credential storage or environment-variable references for secrets.
- Rotate credentials if they may have been exposed.
- Remember that local desktop capabilities depend on OS permissions and an interactive display session.

Read the [security guide](docs/security.md) and [gateway security guide](docs/gateway-security.md) before exposing network-facing services.

## Documentation

| Guide | Coverage |
|---|---|
| [Installation](docs/installation.md) | Platform installers, source setup, first model, verification |
| [CLI reference](docs/cli-reference.md) | Full command groups, options, workflows and removal |
| [Configuration](docs/configuration.md) | Settings, paths, profiles and environment variables |
| [Agentic runtime](docs/agentic-runtime.md) | Agent loop, tools, approvals, execution and recovery |
| [Architecture](ARCHITECTURE.md) | Runtime architecture and component boundaries |
| [API providers](docs/api-providers.md) | Hosted and local model providers |
| [Browser integration](docs/browser-integration.md) | Managed Chromium and local CDP attachment |
| [MCP integration](docs/mcp-integration.md) | MCP transports, setup and trust |
| [Skills](docs/skills.md) | Skill lifecycle and security |
| [Memory architecture](docs/memory-architecture.md) | Session context and memory |
| [Native integrations](docs/native-integrations.md) | Built-in integrations and adapters |
| [Media](docs/media.md) | Media capabilities and setup |
| [Voice](docs/voice.md) | Voice configuration and troubleshooting |
| [Startup automation](docs/startup-automation.md) | User-level startup integration |
| [Gateway security](docs/gateway-security.md) | Authentication, paired nodes and request limits |
| [Troubleshooting](docs/troubleshooting.md) | Common setup and runtime issues |
| [Development](docs/development.md) | Tests, packaging and contribution workflow |

## Project status

IMOS is an actively developed software project. Features and integrations evolve; consult the guides and the source code for the behavior available in the current revision. This repository does not claim production certification, guaranteed compatibility with every provider, or support for integrations that have not been configured and tested.

---

<p align="center">
  <strong>IMOS</strong><br/>
  <sub>One runtime. Many tools. Human-controlled execution.</sub>
</p>
