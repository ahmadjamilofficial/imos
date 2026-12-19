# Configuration

## State locations

By default, IMOS uses `~/.imos`; if the home directory is not writable, some components fall back to a project-local `.imos` directory.

| File/store | Purpose |
|---|---|
| `connections.yaml` | Model, agent and adapter profiles |
| `imos_settings.yaml` | Default model and runtime settings |
| `mcp_servers.yaml` | MCP server commands, URLs and environment-variable references |
| `context.json` | Conversation summaries, project context and user-approved memories |
| `tasks.sqlite3` | Durable task status and progress journal |
| `sessions/` | Session history and parent/child session metadata |
| OS keychain | Model API credentials where supported |

Do not manually paste API keys into YAML. Use the interactive model setup or environment-variable references.

## Model profiles

Use `imos model add` to configure cloud providers, local model servers or custom OpenAI-compatible endpoints. See [API providers](api-providers.md).

## MCP profiles

Use `imos mcp add` for stdio or Streamable HTTP servers. Secret values are passed through environment variables; only variable names are stored. See [MCP integration](mcp-integration.md).

## External agents

Use `imos agents add` to register an installed CLI agent with a workspace and timeout. Delegation requires approval unless the profile is explicitly marked trusted.

## Browser

Use `imos browser attach` only after the user has enabled a local Chromium CDP endpoint. See [browser integration](browser-integration.md).


## Dynamic voice

The dashboard uses ElevenLabs-generated speech rather than generic browser text-to-speech. Configure the provider key and choose an account voice in the Voice panel. The secret is stored in the OS keyring when available, with a private local `.env` fallback. See [dynamic voice](voice.md).
