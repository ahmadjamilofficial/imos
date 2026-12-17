# MCP client integration

IMOS can connect to external Model Context Protocol servers and expose their discovered tools to the model-directed agent loop.

## Supported transports

- **stdio**: starts a local MCP server process for the duration of an agent turn.
- **Streamable HTTP**: connects to a remote MCP server URL.

IMOS initializes each configured server, discovers tools, resources and prompts, converts tool input schemas for the configured model provider, validates arguments against the discovered JSON Schema, invokes the selected tool, and returns the real result to the model. Connections are closed when the agent turn finishes.

## Configure a stdio server

Example using the official filesystem MCP server (replace the path with a directory you intentionally want to expose):

```powershell
imos mcp add filesystem --transport stdio --command npx --arg -y --arg @modelcontextprotocol/server-filesystem --arg C:\Users\YourUser\Projects
imos mcp list
imos mcp test filesystem
imos mcp tools filesystem
```

The server process runs with the permissions of the current user. Only configure servers you trust and restrict filesystem roots to directories you intend to share.

## Configure a remote server

```powershell
$env:GITHUB_MCP_TOKEN = "..."
imos mcp add github --transport http --url https://your-mcp-host.example/mcp --header-env Authorization=GITHUB_MCP_AUTHORIZATION
```

For an authorization header, set the environment variable to the complete value expected by the server, such as a Bearer token. Do not put credentials directly in CLI arguments or configuration files.

## Manage servers

```text
imos mcp add NAME --transport stdio --command EXECUTABLE [--arg ARG ...]
imos mcp add NAME --transport http --url URL [--header-env HEADER=ENV_VAR ...]
imos mcp list
imos mcp test NAME
imos mcp tools [NAME]
imos mcp remove NAME
```

Environment mappings are references: for stdio, `--env CHILD_NAME=EXISTING_ENV_VAR`; for HTTP, `--header-env HEADER=EXISTING_ENV_VAR`. Only the variable names are saved. Secret values remain in the process environment.

## Permissions and trust

- A connected MCP server is an external program or remote service. Its tools and outputs are untrusted.
- Tools with destructive annotations or names suggesting writes, deletion, publication, payments, deployment or other consequential changes require user approval in the agent loop.
- Read-only tools can be invoked without a separate confirmation after the user has configured the server.
- Tool arguments are validated against the server-provided JSON Schema before invocation.
- Do not configure servers that ask IMOS to reveal secrets, bypass access controls, or ignore the user's instructions.
- The server's OS permissions still apply. IMOS does not sandbox arbitrary stdio server processes.

## Current limitations

- The connection lifecycle currently spans one agent turn; long-lived pooled connections and reconnection/backoff are future work.
- The CLI currently supports tool discovery and connection checks; resource and prompt APIs are available to the runtime manager but do not yet have dedicated interactive CLI subcommands.
- OAuth flows and vendor-specific credential brokers are not implemented. Use environment variables for HTTP auth.
- Actual third-party server interoperability must be tested against the exact server, transport, and credentials the user configures.
