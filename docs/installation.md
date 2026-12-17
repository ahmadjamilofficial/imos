# Installation

## Requirements

- Python 3.10 or newer.
- Windows, macOS, or Linux.
- A supported tool-calling model provider for autonomous agent turns.
- Chromium installed through Playwright for the managed browser. Existing Chromium CDP attachment is optional.

## Install from source

```powershell
git clone https://github.com/ahmadjamilofficial/imos.git
cd imos
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -e .
python -m playwright install chromium
imos init
```

On macOS/Linux, activate with `source .venv/bin/activate`.

## First model

The interactive setup wizard asks for a provider and model. For additional connections:

```text
imos model add primary --provider openai --model gpt-4o --default
imos model list
imos model test primary
```

API keys are entered through a hidden prompt and stored in the OS credential store when available. Environment variables are also supported.

## Verify

```text
imos self-test
imos --help
imos run "Inspect the current workspace without changing files."
```

The first-run test may report optional integrations as unavailable until they are configured. See [troubleshooting](troubleshooting.md) before treating an optional adapter as a product failure.
