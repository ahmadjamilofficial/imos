# Installation

## Install with a coding agent

You can ask a terminal-enabled coding agent to install and configure IMOS for your operating system. Copy the prompt below into your coding agent. It covers OS detection, installation, first-run setup, PATH checks, and verification.

```text
You are my coding agent. Install and prepare IMOS on this machine so I can use it from the terminal.

Official project: https://github.com/ahmadjamilofficial/imos
Official installation guide: https://github.com/ahmadjamilofficial/imos/blob/main/docs/installation.md

Work independently through the setup, first identifying the operating system, shell, CPU architecture, available Python version, and whether IMOS is already installed. Use only the official repository and its maintained installer. Do not guess commands or download installers from third-party sources.

1. Inspect the official installation instructions and the platform installer before executing it. Explain any unexpected permissions or system changes and ask me before using administrator privileges, changing system-wide settings, or removing/replacing an existing installation.
2. Install using the supported method for this machine:
   - Windows PowerShell: irm https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.ps1 | iex
   - Windows Command Prompt (CMD): curl.exe -fL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.bat -o "%TEMP%\\imos-install.bat" && call "%TEMP%\\imos-install.bat"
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

The agent should use the official installer for your platform and preserve existing configuration. Review any request for elevated permissions before approving it.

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
curl.exe -fL https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.bat -o "%TEMP%\imos-install.bat" && call "%TEMP%\imos-install.bat"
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
