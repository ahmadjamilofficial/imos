[CmdletBinding()]
param(
    [string]$InstallDir = $(if ($env:IMOS_INSTALL_DIR) { $env:IMOS_INSTALL_DIR } else { Join-Path $env:LOCALAPPDATA "IMOS" }),
    [switch]$SkipWizard,
    [switch]$SkipBrowserInstall,
    [switch]$ValidateOnly
)
$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"
$RepoUrl = "https://github.com/ahmadjamilofficial/imos.git"
$ArchiveUrl = "https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.zip"
$BinDir = Join-Path $env:LOCALAPPDATA "IMOS-bin"
$Esc = [char]27
$Orange = "$Esc[38;5;208m"
$White = "$Esc[38;5;15m"
$Muted = "$Esc[38;5;245m"
$Reset = "$Esc[0m"
$script:InstallLog = Join-Path $env:TEMP "imos-install.log"
if (Test-Path $script:InstallLog) { Remove-Item -LiteralPath $script:InstallLog -Force -ErrorAction SilentlyContinue }
if (-not ("IMOSInstallerLoader" -as [type])) {
    $loaderSource = @(
        'using System;'
        'using System.Threading;'
        'public static class IMOSInstallerLoader {'
        'private static volatile bool running; private static Thread worker;'
        'public static void Start(string label) {'
        'running = true; worker = new Thread(() => {'
        'string[] frames = new string[] { ".", "o", "O", "o", ".", "o", "O", "o", ".", "o" }; int i = 0;'
        'var watch = System.Diagnostics.Stopwatch.StartNew();'
        'while (running) { int color = 15;'
        'Console.Write("\r" + (char)27 + "[38;5;" + color + "m  " + frames[i % 10] + (char)27 + "[0m  " + label + "  " + watch.Elapsed.ToString(@"mm\:ss")); i++; Thread.Sleep(90); }'
        'Console.Write("\r" + (char)27 + "[K"); }); worker.IsBackground = true; worker.Start(); }'
        'public static void Stop() { running = false; if (worker != null) worker.Join(); }'
        '}'
    )
    Add-Type -TypeDefinition ($loaderSource -join [Environment]::NewLine)
}

function Say([string]$Message, [string]$Color = $Orange) {
    [Console]::WriteLine("$Color$Message$Reset")
}

function Write-PixelLogo {
    $glyphs = @{
        I = @("11111","00100","00100","00100","00100","00100","11111")
        M = @("10001","11011","10101","10101","10001","10001","10001")
        O = @("01110","10001","10001","10001","10001","10001","01110")
        S = @("01111","10000","10000","01110","00001","00001","11110")
    }
    for ($row = 0; $row -lt 7; $row++) {
        $bits = ""
        foreach ($character in "IMOS".ToCharArray()) {
            $bits += $glyphs[[string]$character][$row] + "0"
        }
        $pixels = $bits.TrimEnd("0").Replace("1", "#").Replace("0", " ")
        [Console]::WriteLine(("{0}  {1}{2}" -f $Orange, $pixels, $Reset))
    }
}
function Step([string]$Name, [scriptblock]$Action, [switch]$ShowOutput) {
    $started = [Diagnostics.Stopwatch]::StartNew()
    if ($Name -match "wizard") {
        Say "  *  $Name" $Orange
        & $Action
    } else {
        if ($ShowOutput) { Say "  *  $Name" $Orange }
        else { [IMOSInstallerLoader]::Start($Name) }
        try {
            if ($ShowOutput) {
                & $Action 2>&1 | Tee-Object -FilePath $script:InstallLog -Append
            } else {
                & $Action *>> $script:InstallLog
            }
        } catch {
            [Console]::WriteLine(("{0}[FAIL]{1}  {2}" -f $Orange, $Reset, $Name))
            throw
        } finally {
            if (-not $ShowOutput) { [IMOSInstallerLoader]::Stop() }
        }
    }
    $started.Stop()
    [Console]::WriteLine(("{0}[OK]{1}  {2}  {3}({4}s){1}" -f $Orange, $Reset, $Name, $Muted, [math]::Round($started.Elapsed.TotalSeconds, 1)))
}
function Find-Python {
    # Prefer the interpreter selected on PATH (including actions/setup-python),
    # then fall back to the Windows py launcher.
    if (Get-Command python -ErrorAction SilentlyContinue) {
        & python --version *> $null
        if ($LASTEXITCODE -eq 0) { return @("python") }
    }
    if (Get-Command py -ErrorAction SilentlyContinue) {
        & py -3 --version *> $null
        if ($LASTEXITCODE -eq 0) { return @("py", "-3") }
    }
    throw "Python 3.10 or newer was not found. Install Python and enable Add Python to PATH."
}
function Test-Checkout([string]$Path) {
    return (Test-Path (Join-Path $Path "setup.py")) -and
           (Test-Path (Join-Path $Path "imos\cli.py")) -and
           (Test-Path (Join-Path $Path "requirements.txt"))
}
try {
    Write-Host ""
    Say "+-  WELCOME TO IMOS  -+" $Muted
    Write-PixelLogo
    Say "  A focused, staged installation" $Muted
    Say "------------------------------------------------------------"
    if ($ValidateOnly) {
        $pythonCommand = Find-Python
        Say "PowerShell engine parsed; Python launcher found: $($pythonCommand -join ' ')" $Orange
        $global:LASTEXITCODE = 0
        return
    }

    $pythonCommand = Find-Python
    if ($pythonCommand[0] -eq "py") {
        $pythonVersion = & py -3 -c "import sys; print('%d.%d' % sys.version_info[:2])"
    } else {
        $pythonVersion = & python -c "import sys; print('%d.%d' % sys.version_info[:2])"
    }
    if ($LASTEXITCODE -ne 0) { throw "Unable to determine Python version." }
    $version = [version]($pythonVersion.Trim() + ".0")
    if ($version -lt [version]"3.10.0") { throw "Python 3.10 or newer is required; found $pythonVersion." }
    Say "Python $pythonVersion detected" $Orange

    $InstallDir = [Environment]::ExpandEnvironmentVariables($InstallDir)
    $parent = Split-Path -Parent $InstallDir
    if (-not (Test-Path $parent)) { New-Item -ItemType Directory -Path $parent -Force | Out-Null }

    if (Test-Path $InstallDir) {
        if (-not (Test-Checkout $InstallDir) -and (Get-ChildItem -Force -LiteralPath $InstallDir | Measure-Object).Count -gt 0) {
            $stamp = Get-Date -Format "yyyyMMdd-HHmmss"
            $InstallDir = "$InstallDir-$stamp"
            Say "Existing target is not an IMOS checkout. Preserving it and using $InstallDir" $Muted
            New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
        }
    } else {
        New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
    }

    if (-not (Test-Checkout $InstallDir)) {
        $stage = Join-Path $env:TEMP ("imos-stage-" + [guid]::NewGuid().ToString("N"))
        $zip = "$stage.zip"
        try {
            $downloaded = $false
            if (Get-Command git -ErrorAction SilentlyContinue) {
                if ((Get-ChildItem -Force -LiteralPath $InstallDir | Measure-Object).Count -eq 0) {
                    Remove-Item -LiteralPath $InstallDir -Force
                    try {
                        Step "Cloning IMOS repository" {
                            git clone --depth 1 $RepoUrl $InstallDir
                            if ($LASTEXITCODE -ne 0) { throw "Git clone failed." }
                        }
                        $downloaded = Test-Checkout $InstallDir
                    } catch {
                        Say "Git clone failed; falling back to the official source archive." $Muted
                        Remove-Item -LiteralPath $InstallDir -Recurse -Force -ErrorAction SilentlyContinue
                        New-Item -ItemType Directory -Path $InstallDir -Force | Out-Null
                    }
                } else {
                    throw "The selected installation directory is not empty and is not a valid IMOS checkout."
                }
            }
            if (-not $downloaded) {
                Step "Downloading IMOS source archive" {
                    Invoke-WebRequest -UseBasicParsing -Uri $ArchiveUrl -OutFile $zip
                    Expand-Archive -LiteralPath $zip -DestinationPath $stage -Force
                    $source = Join-Path $stage "imos-main"
                    if (-not (Test-Checkout $source)) { throw "Archive does not contain the expected IMOS files." }
                    Copy-Item -Path (Join-Path $source "*") -Destination $InstallDir -Recurse -Force
                }
            }
        } finally {
            Remove-Item -LiteralPath $zip -Force -ErrorAction SilentlyContinue
            Remove-Item -LiteralPath $stage -Recurse -Force -ErrorAction SilentlyContinue
        }
    }
    if (-not (Test-Checkout $InstallDir)) { throw "Repository validation failed: required IMOS files are missing." }
    Say "Source ready: $InstallDir" $Orange

    $venvPython = Join-Path $InstallDir "venv\Scripts\python.exe"
    if (-not (Test-Path $venvPython)) {
        Step "Creating virtual environment" {
            if ($pythonCommand[0] -eq "py") { & py -3 -m venv (Join-Path $InstallDir "venv") }
            else { & python -m venv (Join-Path $InstallDir "venv") }
            if ($LASTEXITCODE -ne 0) { throw "Virtual environment creation failed." }
        }
    } else { Say "Reusing existing virtual environment" $Orange }

    Step "Upgrading pip" {
        & $venvPython -m pip install --upgrade pip --progress-bar on --timeout 30 --retries 2
        if ($LASTEXITCODE -ne 0) { throw "pip upgrade failed." }
    } -ShowOutput
    Step "Installing project dependencies" {
        & $venvPython -m pip install -r (Join-Path $InstallDir "requirements.txt") --progress-bar on --timeout 30 --retries 2
        if ($LASTEXITCODE -ne 0) { throw "Dependency installation failed." }
    } -ShowOutput
    Step "Installing IMOS CLI" {
        & $venvPython -m pip install -e $InstallDir --progress-bar on --timeout 30 --retries 2
        if ($LASTEXITCODE -ne 0) { throw "IMOS package installation failed." }
    } -ShowOutput
    if (-not $SkipBrowserInstall) {
        Step "Installing Playwright Chromium" {
            & $venvPython -m playwright install chromium
            if ($LASTEXITCODE -ne 0) { throw "Playwright browser installation failed." }
        } -ShowOutput
    } else { Say "Skipping browser installation." $Muted }

    $env:IMOS_HOME = $InstallDir
    $env:PYTHONPATH = $InstallDir
    if (-not (Test-Path (Join-Path $InstallDir ".env"))) {
        $example = Join-Path $InstallDir ".env.example"
        if (Test-Path $example) { Copy-Item $example (Join-Path $InstallDir ".env") }
        else { New-Item -ItemType File -Path (Join-Path $InstallDir ".env") | Out-Null }
    }
    Step "Initialising IMOS configuration" {
        Push-Location $InstallDir
        try {
            & $venvPython -c "from pathlib import Path; from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary; print_bootstrap_summary(initialize_imos_runtime(Path.cwd()))"
            if ($LASTEXITCODE -ne 0) { throw "IMOS bootstrap failed." }
        } finally { Pop-Location }
    }

    if (-not (Test-Path $BinDir)) { New-Item -ItemType Directory -Path $BinDir -Force | Out-Null }
    $launcher = Join-Path $BinDir "imos.cmd"
    $launcherContent = "@echo off" + [Environment]::NewLine + '"' + $venvPython + '" -m imos.cli %*' + [Environment]::NewLine
    [System.IO.File]::WriteAllText($launcher, $launcherContent, [System.Text.Encoding]::ASCII)
    if (-not (Test-Path -LiteralPath $launcher -PathType Leaf)) { throw "Failed to create the IMOS launcher at $launcher." }
    Say "Created launcher: $launcher" $Orange

    $clearLauncher = Join-Path $BinDir "clear.cmd"
    $clearContent = "@echo off" + [Environment]::NewLine + "cls" + [Environment]::NewLine
    [System.IO.File]::WriteAllText($clearLauncher, $clearContent, [System.Text.Encoding]::ASCII)
    if (-not (Test-Path -LiteralPath $clearLauncher -PathType Leaf)) { throw "Failed to create the CMD clear alias at $clearLauncher." }
    Say "Created CMD clear alias: $clearLauncher" $Orange

    $oldPath = [Environment]::GetEnvironmentVariable("Path", "User")
    $entries = @($oldPath -split ";" | Where-Object { $_ -and $_.TrimEnd("\") -ine $BinDir.TrimEnd("\") })
    [Environment]::SetEnvironmentVariable("Path", (($entries + $BinDir) -join ";"), "User")
    Say "Registered launcher directory in user PATH" $Orange

    Step "Checking CLI entry point" {
        & $venvPython -m imos.cli --help
        if ($LASTEXITCODE -ne 0) { throw "CLI entry point check failed." }
    }
    Step "Checking MCP commands" {
        & $venvPython -m imos.cli mcp --help
        if ($LASTEXITCODE -ne 0) { throw "MCP command check failed." }
    }
    Step "Checking wake commands" {
        & $venvPython -m imos.cli wake --help
        if ($LASTEXITCODE -ne 0) { throw "Wake command check failed." }
    }
    Step "Checking runtime status" {
        & $venvPython -m imos.cli status
        if ($LASTEXITCODE -ne 0) { throw "Runtime status check failed." }
    }
    Step "Checking generated imos launcher" {
        & $launcher --help
        if ($LASTEXITCODE -ne 0) { throw "Generated launcher check failed." }
    }
    Say "The microphone wake listener is not enabled automatically. This preserves microphone privacy; it can be configured separately if explicitly desired." $Muted

    Step "Installing MCP integration" {
        & $venvPython -m imos.cli mcp install
        if ($LASTEXITCODE -ne 0) { throw "MCP integration installation failed." }
    }

    if (-not $SkipWizard) {
        $answer = Read-Host "Run first-time setup wizard (models, services, integrations)? [Y/n]"
        if ($answer -notmatch "^(n|no)$") {
            Step "Running first-time setup wizard" {
                Push-Location $InstallDir
                try {
                    & $venvPython -c "from pathlib import Path; from setup.wizard import run_setup_wizard; root=Path.cwd(); run_setup_wizard(root, root, forced=True)"
                    if ($LASTEXITCODE -ne 0) { throw "Setup wizard failed." }
                } finally { Pop-Location }
            }
        }
    } else { Say "Skipping first-time setup wizard." $Muted }

    Write-Host ""
    Say "============================================================"
    Say "  IMOS INSTALLATION COMPLETED" $Orange
    Say "============================================================"
    Write-Host "  Install directory : $InstallDir"
    Write-Host "  Start IMOS        : imos"
    Write-Host "  Dashboard         : http://127.0.0.1:7070"
    Write-Host "  Services          : /services"
    Write-Host "  Repository        : $RepoUrl"
    Say "Open a new terminal window before running imos." $Muted
    $global:LASTEXITCODE = 0
}
catch {
    Write-Host ""
    Say ("[ERROR] " + $_.Exception.Message) $Orange
    Say "Installation stopped. No success message was emitted." $Orange
    if (Test-Path $script:InstallLog) {
        Say "Last installer output:" $Muted
        Get-Content -LiteralPath $script:InstallLog -Tail 18 | ForEach-Object { Write-Host "  $_" }
    }
    Say "Diagnostic log: $script:InstallLog" $Muted
    $global:LASTEXITCODE = 1
    return
}
