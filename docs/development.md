# Development guide

## Setup

```bash
python -m venv .venv
python -m pip install -e .
python -m playwright install chromium
```

## Validation

```bash
python -m compileall -q imos gateway_runtime core
python -m imos.cli --help
python -m pytest -q
python -m pip wheel . --no-deps --wheel-dir dist
```

GitHub Actions additionally installs the built wheel, checks CLI entrypoints, runs focused agent/MCP/browser/startup/recovery tests, and executes the complete test suite. A Windows workflow exercises OS process inspection, shell execution, browser navigation and model-tool round trips.

## Engineering principles

- Implement real tool calls, not mocked success.
- Keep provider-specific behavior behind adapters.
- Treat external content as untrusted.
- Add tests for both success and denied/failed paths.
- Keep credentials out of logs and committed configuration.
- Update documentation only after behavior is implemented.
- Record environmental limitations instead of masking them.
