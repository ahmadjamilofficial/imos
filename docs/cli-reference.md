# CLI reference

Run `imos --help` or `imos COMMAND --help` for the live command list.

| Command | Purpose |
|---|---|
| `imos init` | First-run setup |
| `imos chat` | Interactive conversation |
| `imos run PROMPT` | Execute a natural-language task |
| `imos model add/list/test/use/remove` | Model profile management; the agent can also manage profiles conversationally with approval |
| `imos mcp add/list/test/tools/remove` | MCP client configuration; `--trusted` is an explicit trust opt-in; the agent can also manage servers conversationally with approval |
| `imos agents add/list/test/remove` | External agent CLI profiles; conversational setup is also available with approval |
| `imos browser attach/tabs/detach` | Authorized Chromium CDP attachment |
| `imos tasks list/show/resume/cancel` | Persistent task journal |
| `imos memory list/get/set/delete/history` | User memories and conversation history |
| `imos automation startup add/list/remove` | User-level login automation |
| `imos sessions list/status/history` | Session continuity |
| `imos self-test` | Runtime diagnostics |
| `imos audit` | Recent audit entries |
| `imos tools` | Adapter and capability catalog |

Some commands require a configured model, local service, installed CLI, credentials or interactive approval. A command being present in help does not imply every optional integration is connected.
