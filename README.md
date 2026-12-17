
## IMOS

**Intelligent Machine Operating System** — unifies AI models, IDEs, terminals, browser automation, apps, and local machine execution into one persistent runtime.

Stop losing context across ChatGPT, Claude, Cursor, browsers, and automation workflows. IMOS provides a visible coordination layer with shared memory, routing, permissions, auditability, and execution control across your entire workflow stack.

Run `imos` for the CLI operator, open the dashboard at http://127.0.0.1:7070, and see [IMOS_README.md](IMOS_README.md) for architecture, adapters, MCP, and setup. Read [the agentic runtime guide](docs/agentic-runtime.md) for the dynamic tool loop, supported model providers, and approval boundaries.

## Setup

1. `pip install -r requirements.txt`
2. `playwright install chromium`
3. Create `~/.openclaw/config.json` using the config example below.

## Config example

```json
{
  "model": {
    "provider": "anthropic",
    "model": "claude-opus-4-5",
    "api_key": "sk-ant-..."
  },
  "tokens": {
    "vercel": "vercel-token",
    "netlify": "netlify-token",
    "github": "github-token"
  }
}
```

## Usage

Run `imos` or `connect` for the unified persistent agentic REPL. Use `imos chat --session <name>` to open a named session. The older assistant code remains in the repository but is not used by the standard launchers.

## Example goals

1. Build a landing page for an AI startup and save it in the current workspace.
2. Research the latest authentication patterns for SaaS apps and summarize them in a markdown file.
3. Create a FastAPI backend with a health check endpoint and test it locally.
4. Deploy the current frontend project to Vercel and report the deployment URL.
5. Open a browser, navigate to a site, and capture a screenshot.
