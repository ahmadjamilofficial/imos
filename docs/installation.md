# Installation

## Requirements

- Python 3.10 or newer.
- Windows, macOS, or Linux.
- A supported tool-calling model provider for autonomous agent turns.
- Chromium installed through Playwright for the managed browser. Existing Chromium CDP attachment is optional.

## Quick install

These commands fetch the maintained installer from the official repository; you do not need to clone the source first.

### Windows PowerShell

Run this single line in PowerShell:

```powershell
irm https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.ps1 | iex
```

### Windows Command Prompt (CMD)

Run this single line in CMD:

```cmd
curl.exe -fL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.bat -o "%TEMP%\\imos-install.bat" && call "%TEMP%\\imos-install.bat"
```

This downloads and invokes the official batch entry point, which runs the same PowerShell installation engine. curl.exe is included with supported modern Windows versions.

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

The source install is intended for contributors and developers. For normal use, prefer the maintained platform installer.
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
