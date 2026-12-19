# IMOS CLI user guide

This guide is for people who operate IMOS from a terminal. It covers the installed `imos` command: installation, first-run setup, model configuration, interactive and one-shot tasks, sessions, task recovery, connectors, external agents, MCP servers, browser attachment, skills, memory, context handoff, startup automation, voice wake service, account commands, diagnostics and removal.

It documents the CLI shipped in `imos/cli.py`. Optional integrations still require their own software, credentials, permissions and configuration. A command being available does not mean a provider is connected.

## 1. Install IMOS

### Requirements

- Python 3.11 recommended (the project runtime and CI target Python 3.11).
- Windows, macOS or Linux.
- A supported tool-calling model for agent execution.
- Network access for cloud providers and package installation.
- Playwright Chromium for the managed browser feature.

### Quick install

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

Windows installs under `%LOCALAPPDATA%\IMOS` and creates a global `imos` launcher. macOS/Linux installs under `~/imos` and creates `~/.local/bin/imos`. Open a new terminal after installation and ensure `~/.local/bin` is on PATH on macOS/Linux.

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

The editable install exposes three entry points: `imos`, `connect` and `connectai`. The primary user-facing command is `imos`.
### Verify the installation

```bash
imos --help
imos self-test
imos status
imos model list
```

Some checks may show optional adapters as missing or disconnected until configured. This is expected on a fresh installation.

## 2. Learn the command structure

Every command supports contextual help:

```bash
imos --help
imos model --help
imos model add --help
imos mcp add --help
```

General syntax:

```text
imos [COMMAND] [OPTIONS] [ARGUMENTS]
```

Running `imos` with no subcommand opens the default interactive chat session. Most commands print structured JSON so scripts and operators can inspect their results.

### Main command map

| Command | What it does |
|---|---|
| `imos` | Start interactive chat in the default session |
| `imos init` | Run first-time setup |
| `imos chat` / `imos shell` | Start an interactive named session |
| `imos run "goal"` | Execute one natural-language task |
| `imos start` | Start the dashboard/runtime |
| `imos dashboard` | Open the dashboard |
| `imos model ...` | Add, inspect, test, select or remove model profiles |
| `imos adapters ...` | Inspect and manage adapter configuration |
| `imos connect` | List or configure catalogued service connectors |
| `imos tasks ...` | Inspect, cancel or resume task records |
| `imos sessions ...` | List and inspect conversation sessions |
| `imos memory ...` | Manage saved memories and inspect history |
| `imos context ...` | Import, export and hand off project/session context |
| `imos agents ...` | Configure external agent CLI tools |
| `imos mcp ...` | Configure Model Context Protocol servers |
| `imos browser ...` | Attach to and inspect an authorized local Chromium session |
| `imos skill ...` | Install, inspect, trust and remove skills |
| `imos automation startup ...` | Manage applications launched at user login |
| `imos wake ...` | Manage the optional voice wake service |
| `imos palette ...` | Configure shell/dashboard appearance |
| `imos status`, `models`, `tools`, `history`, `audit` | Inspect runtime state |
| `imos self-test` | Run runtime diagnostics |
| `imos login`, `logout`, `whoami` | Account authentication commands |
| `imos uninstall` | Remove the installed package and its launch helpers |

## 3. First-run setup and model configuration

### Run the setup wizard

```bash
imos init
imos init --workspace ./my-project
```

The wizard initializes the local IMOS setup and can use the supplied workspace as its starting project directory.

### Add a model

The recommended path is `imos model add`:

```bash
imos model add primary --provider openai --model gpt-4o --default
```

Other supported provider presets include:

- `anthropic`
- `groq`
- `openrouter`
- `deepseek`
- `gemini`
- `ollama`
- `lmstudio`
- `vllm`
- `custom`

Examples:

```bash
# Hosted provider
imos model add claude-main --provider anthropic --model claude-3-7-sonnet-latest

# Local Ollama endpoint
imos model add local-qwen --provider ollama --model qwen2.5 --base-url http://localhost:11434/v1

# Local LM Studio endpoint
imos model add lmstudio-local --provider lmstudio --model your-loaded-model --base-url http://localhost:1234/v1

# Any OpenAI-compatible endpoint
imos model add my-server --provider custom --model my-model --base-url http://localhost:8000/v1

# Use an environment variable as the credential source
imos model add hosted-model --provider openai --model gpt-4o --api-key-env OPENAI_API_KEY
```

For cloud providers, if you do not supply `--api-key-env`, the CLI prompts for the key with hidden input. Local presets such as Ollama, LM Studio and vLLM do not prompt for a key by default. For compatible providers, supply the correct base URL and model/deployment ID.

**Credential hygiene:** avoid `--api-key` because command arguments can be recorded in shell history or process listings. Prefer the hidden interactive prompt or `--api-key-env`. Do not commit keys or paste them into project files.

### Inspect and switch models

```bash
imos model list
imos model test primary
imos model use local-qwen
imos model remove local-qwen
imos models
```

- `model list` shows configured model connections and their status.
- `model test NAME` checks the selected connection's health. A failure usually means the endpoint, model ID, credential or local server needs attention.
- `model use NAME` sets the named model as the default model and synthesis model.
- `model remove NAME` removes its configuration and attempts to delete its stored keychain credential.
- `models` shows model-category service connections and configured model adapters.

### Adapter commands

```bash
imos adapters list
imos adapters add model my-model --provider openai --model gpt-4o
imos adapters add webapp my-browser --provider browser
imos adapters test my-model
imos adapters remove my-browser
```

The generic adapter command is lower-level than `imos model add`. For model connections, use `imos model add` because it applies provider presets and credential handling. For non-model adapters, `adapters add` saves the supplied adapter type, name and provider. It does not automatically install missing third-party software.

## 4. Run tasks and use interactive chat

### One-shot task

```bash
imos run "Summarize the files in this folder without modifying them"
```

The prompt is a required positional argument. Quote multi-word prompts so the shell passes them as one argument.

### Persistent named session

```bash
imos run "Inspect this repository and explain its architecture" --session repo-review
imos chat --session repo-review
```

The session name allows later turns to continue in the same conversation context. If omitted, the session name defaults to `default`.

### Interactive chat

```bash
imos
imos chat
imos chat --session product-work
imos shell --session product-work
```

Type a message at the `imos>` prompt. Enter `exit` or `quit` to leave the interactive loop.

### Target adapters

```bash
imos run "Review the code" --adapters local_ide,primary
```

The `--adapters` option accepts a comma-separated list of adapter names. Use names that appear in `imos adapters list` or `imos tools`.

### Specialist / multi-model mode

```bash
imos run "Compare the implementation and propose improvements" --beast
imos chat --session research --beast
```

`--beast` enables broader multi-model analysis and specialist delegation. It only has an effect when compatible specialist adapters are configured. It does not create provider accounts or install external agent CLIs.

### Approvals

IMOS may pause and ask you to approve a consequential action. Review the capability, reason and target before answering. Decline if the target or effect is unclear. The model cannot approve its own action.

Examples of operations that may require confirmation include destructive file changes, sensitive file reads, browser form submissions, uploads and consequential desktop input. Keep approval checks enabled.

## 5. Tasks: inspect, cancel and resume

Tasks are execution records, distinct from chat sessions.

```bash
# Show recent task records
imos tasks list

# Show up to 100 records
imos tasks list --limit 100

# Filter tasks to a session ID
imos tasks list --session SESSION_ID

# Inspect one task
imos tasks show TASK_ID

# Request cancellation
imos tasks cancel TASK_ID

# Resume an eligible interrupted/failed task
imos tasks resume TASK_ID
```

Cancellation is cooperative: the active agent stops at its next safe checkpoint; it is not a force-kill command. Resume creates a linked new task execution using the prior task context. It is not a guarantee that an interrupted external side effect will be repeated safely. Check the original task and any external system before resuming operations that send messages, publish content, modify remote resources or spend money.

## 6. Sessions and conversation history

```bash
imos sessions list
imos sessions status SESSION_ID
imos sessions history SESSION_ID
imos sessions history SESSION_ID --limit 100
imos sessions export SESSION_ID
```

- `list` prints known sessions.
- `status` shows the selected session's current state.
- `history` prints messages for the session.
- `export` prints the session export payload as JSON.

The top-level `imos history` command prints recent global context history (up to the implementation's default window), while `imos memory history` lets you choose a limit.

## 7. Service connectors and adapter inventory

### Browse the connector catalog

```bash
imos connect
```

This prints the available connector catalog, including provider IDs, categories and required field names.

### Add a connector

```bash
imos connect --add PROVIDER_ID
imos connect --add PROVIDER_ID --name my-connection
```

The CLI prompts for each catalogued field. Secret fields use hidden input. The provider ID must exactly match an entry in the catalog. This command stores a service connection; it is separate from `imos model add` and from MCP server configuration.

### Inspect capabilities

```bash
imos adapters list
imos tools
imos status
```

- `adapters list` shows loaded adapter names, types and statuses.
- `tools` shows loaded adapters and the available capability catalog.
- `status` shows configured adapter records and currently loaded adapter statuses.

A catalog entry is not proof of a working integration. Configure credentials and prerequisites, then test the connection.

## 8. External agent CLI integrations

External agents are command-line programs installed separately on your computer. IMOS can delegate work to a configured executable.

### Register an agent

```bash
imos agents add claude-agent --command claude --workspace .
```

More options:

```bash
imos agents add my-agent \
  --command agent-cli \
  --arg=--quiet \
  --workspace ./project \
  --prompt-mode stdin \
  --timeout 600 \
  --env API_KEY=MY_AGENT_API_KEY
```

Options:

- `--command`: required executable name or path.
- `--arg`: fixed argument; repeat it for multiple arguments.
- `--workspace`: working directory (defaults to current directory).
- `--prompt-mode`: `argument` (default) or `stdin`.
- `--timeout`: seconds, from 10 to 1800 (default 300).
- `--env CHILD_NAME=EXISTING_ENV_VAR`: explicitly map an existing environment variable into the child process. Secrets are not inherited automatically.
- `--trusted`: bypass per-task approval for this configured agent. Use only after reviewing and accepting the executable's behavior.

### Inspect, test and remove

```bash
imos agents list
imos agents test claude-agent
imos agents remove claude-agent
```

The test checks whether the configured executable can be found and reports its workspace. It does not certify the external service's account access or the correctness of its outputs.

## 9. MCP servers and editor setup

MCP (Model Context Protocol) servers expose tools to IMOS. IMOS supports stdio servers and Streamable HTTP servers.

### Install generated editor configurations

```bash
imos mcp install
# Alias:
imos install mcp
```

The installer writes supported editor MCP configuration files for the current user. Review the generated configuration and restart or reload the editor if needed.

### Add a stdio server

```bash
imos mcp add filesystem \
  --transport stdio \
  --command npx \
  --arg -y \
  --arg @modelcontextprotocol/server-filesystem \
  --arg ./workspace
```

### Add a Streamable HTTP server

```bash
imos mcp add my-http-server --transport http --url https://example.com/mcp
```

For authentication, map an HTTP header to an existing environment variable:

```bash
imos mcp add secured-server \
  --transport http \
  --url https://example.com/mcp \
  --header-env Authorization=MY_MCP_AUTH_HEADER
```

For stdio process environment variables, use `--env CHILD_NAME=EXISTING_ENV_VAR`. Repeat `--env` or `--header-env` for multiple mappings. The value after `=` is the name of an environment variable already available to IMOS; do not put the secret itself there.

### Trust model

```bash
imos mcp add readonly-server --transport http --url https://example.com/mcp --trusted
```

By default, MCP tools are subject to approval. `--trusted` is an explicit trust opt-in; annotated read-only tools from a trusted server may run without per-call approval. Trust only servers you control or have reviewed.

### List, test, inspect tools and remove

```bash
imos mcp list
imos mcp test my-http-server
imos mcp tools
imos mcp tools my-http-server
imos mcp remove my-http-server
```

If a server fails to connect, check its executable, arguments, working directory, URL, environment-variable mappings and server logs.

## 10. Browser integration

By default, the browser adapter can launch its own Playwright-managed Chromium instance. It is headless by default. This is different from attaching to an already running browser profile.

### Attach to a local Chromium debugging endpoint

Start Chromium yourself with remote debugging enabled, then configure its local CDP endpoint:

```bash
imos browser attach
# Or provide a different local CDP endpoint:
imos browser attach --cdp-url http://127.0.0.1:9222
```

Inspect tabs and detach:

```bash
imos browser tabs
imos browser detach
```

The default endpoint is `http://127.0.0.1:9222`. The CLI validates the endpoint and stores an attachment profile named `local_browser`. It does not launch remote debugging on your behalf. Treat a CDP endpoint as privileged access to the browser session: do not expose it to a network or untrusted process.

To return to the IMOS-managed browser, run `imos browser detach`.

## 11. Skills

Skills extend the agent with locally installed Python handlers. Installing a skill does not automatically trust it.

```bash
imos skill list
imos skill install ./path/to/skill-directory
```

After installation, inspect the skill's files and dependencies. Then explicitly trust it:

```bash
imos skill trust SKILL_NAME
```

You can use `--yes` to skip the confirmation prompt only after you have reviewed the code:

```bash
imos skill trust SKILL_NAME --yes
```

Other lifecycle commands:

```bash
imos skill untrust SKILL_NAME
imos skill update ./path/to/updated-skill-directory
imos skill remove SKILL_NAME
imos skill remove SKILL_NAME --yes
```

Updating a skill revokes its previous trust. Review the updated code before trusting it again. A trusted skill runs Python code with IMOS's process privileges; it is not sandboxed merely because it is called a skill.

## 12. Memory and context

### Saved memories

```bash
imos memory
imos memory --limit 50
imos memory list
imos memory get KEY
imos memory set KEY "A concise fact to retain"
imos memory delete KEY
imos memory history --limit 50
```

- `memory` without a subcommand displays recent conversation history.
- `list` and `get` inspect saved memory records.
- `set` creates or updates a memory.
- `delete` asks for confirmation before deleting the selected key.
- `history` displays recent conversation history with a configurable limit.

### Export and load context capsules

```bash
imos context export
imos context export --session project-alpha --out ./project-alpha.imos
imos context load ./project-alpha.imos
```

An `.imos` capsule bundles supported session/project context for transfer. Loading a capsule imports its project context and records a context-history entry; it does not restore every external application state or recreate remote side effects.

### Import context

Import an existing capsule:

```bash
imos context import ./project-alpha.imos
```

Import a text file as context:

```bash
imos context import ./notes.md
```

Create a source-labelled starter capsule:

```bash
imos context import --from cursor --project my-project
imos context import --from github --repo owner/repository
```

The source-labelled form creates a context capsule with source/project metadata. It does not fetch private repository data or synchronize an external account by itself.

### Hand off context to another tool

```bash
imos context handoff --to cursor --session project-alpha
imos context handoff --to claude --context ./project-alpha.imos
```

The command exports the session if no capsule path is supplied, then writes a handoff artifact for the named target. It does not automatically launch or authenticate the target application.

## 13. Startup automation

Startup automation creates a user-level login entry for an application or command. Review the command and arguments carefully; it will run when your user logs in.

### Add an entry

```bash
imos automation startup add local-dashboard --command python --arg app.py --cwd ./my-app
```

Optional URL and wait behavior:

```bash
imos automation startup add local-dashboard \
  --command python \
  --arg app.py \
  --cwd ./my-app \
  --url http://127.0.0.1:8000 \
  --wait-seconds 30
```

The CLI asks for confirmation before creating the entry. The optional URL must be HTTP(S). Wait seconds can be from 0 to 300.

### List and remove

```bash
imos automation startup list
imos automation startup remove local-dashboard
```

Removal also asks for confirmation.

## 14. Voice wake service

The optional wake service can be controlled from the CLI:

```bash
imos wake status
imos wake start
imos wake stop
imos wake install
imos wake uninstall
```

Aliases:

```bash
imos install wake
```

- `start` starts the background service.
- `stop` stops it.
- `status` prints its current state.
- `install` installs user-level autostart and starts the service.
- `uninstall` removes the autostart entry and stops the service.

The wake service and dashboard ElevenLabs speech output are separate features. The CLI wake commands do not configure an ElevenLabs API key or guarantee a continuous real-time voice conversation. Microphone availability and OS permissions are required for local voice input.

## 15. Dashboard and runtime process

```bash
imos dashboard
imos start
imos start --no-browser
```

- `dashboard` checks the local dashboard endpoint, starts the runtime if needed and opens the browser.
- `start` starts the dashboard/runtime and opens the browser.
- `start --no-browser` launches the server without opening a browser.

The dashboard uses the configured local port (default 7070) and binds to localhost by default. Keep it local unless you have separately configured authentication, TLS, origin/CSRF protections and network access controls.

## 16. Appearance

```bash
imos palette
imos palette list
imos palette set --shell dark --dashboard dark
```

The command prints or updates the saved UI palette configuration. Available palette names depend on the UI configuration supported by the installed version; use `imos palette list` to inspect the current values.

## 17. Account commands

```bash
imos login
imos whoami
imos logout
```

These commands invoke IMOS account authentication. They are separate from model-provider API keys and separate from connector credentials. A successful account login does not automatically configure OpenAI, Anthropic, MCP or other third-party services.

## 18. Diagnostics and observability

```bash
imos self-test
imos status
imos tools
imos adapters list
imos model list
imos agents list
imos mcp list
imos tasks list
imos sessions list
imos audit
imos audit --limit 100
imos history
```

- `self-test` runs built-in runtime checks and prints a JSON report.
- `status` reports configured and loaded adapters.
- `tools` reports loaded adapters and the capability catalog.
- `audit` prints recent structured audit entries (default 40).
- `history` prints recent global conversation/context history.
- `tasks`, `sessions`, and integration-specific list commands inspect their own records.

When reporting a problem, include the failing command, the relevant error text and the non-secret portion of the diagnostic output. Redact API keys, access tokens, cookies, authorization headers and private file contents.

## 19. Uninstall

```bash
imos uninstall
```

Uninstall removes the installed `connectai` Python package, supported command launchers, and the optional wake-service autostart entry. The command intentionally leaves the repository checkout and `~/.imos` data in place. Back up any data you want to keep before manually removing local state.

## 20. Troubleshooting

### `imos` is not recognized

- Activate the virtual environment where IMOS was installed.
- Re-run `python -m pip install -e .` from the repository root.
- Check that the environment's Scripts (Windows) or bin (macOS/Linux) directory is on PATH.
- Open a new terminal after changing PATH.

### Model connection fails

- Run `imos model list` and `imos model test NAME`.
- Verify the provider preset, exact model ID and endpoint URL.
- Check the expected environment variable is set in the same shell.
- For Ollama/LM Studio/vLLM, confirm the local server is running and the model is loaded.
- Confirm the selected model supports the tool-calling interface required by agent execution.

### Browser tools are unavailable

- Install Chromium: `python -m playwright install chromium`.
- For CDP attachment, start local Chromium with remote debugging enabled and use the exact local endpoint.
- Run `imos browser tabs` after `imos browser attach`.
- Do not expose the debugging endpoint to other machines.

### MCP server does not connect

- Run `imos mcp test SERVER_NAME` and `imos mcp tools SERVER_NAME`.
- Check the command exists on PATH, arguments are correct, and `--cwd` points to the intended directory.
- For HTTP, verify the URL and header-to-environment mappings.
- Check that the referenced environment variables exist in the shell that launches IMOS.

### External agent cannot be found

- Install the external CLI independently.
- Confirm its executable is available on PATH.
- Run `imos agents test NAME`.
- Check the configured workspace and timeout.

### Permission or approval surprises

- Read the requested capability and target before approving.
- Do not mark an unreviewed MCP server, skill or external agent as trusted.
- Prefer read-only tasks first and keep consequential operations behind approval.

### Task stopped or failed

- Inspect it with `imos tasks show TASK_ID`.
- Check the task's session and external side effects before resuming.
- Use `imos tasks resume TASK_ID` only when repeating the remaining work is safe.
- Remember that task journaling does not make every third-party action transactional or exactly-once.

## 21. Keep this reference current

The CLI evolves. The installed command's help is the final authority for the exact options in a given release:

```bash
imos --help
imos COMMAND --help
imos GROUP SUBCOMMAND --help
```

If a command or option shown here differs from your installed help, follow the installed version and report the discrepancy so the guide can be updated.
