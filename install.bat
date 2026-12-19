@echo off
setlocal EnableExtensions DisableDelayedExpansion
title IMOS Installer

rem Enable ANSI colours on modern Windows terminals.
for /F "delims=" %%a in ('echo prompt $E^| cmd') do set "ESC=%%a"
set "RESET=%ESC%[0m"
set "ORANGE=%ESC%[38;5;208m"
set "GREEN=%ESC%[38;5;82m"
set "RED=%ESC%[38;5;196m"
set "MUTED=%ESC%[38;5;245m"

set "REPO_URL=https://github.com/ahmadjamilofficial/imos.git"
set "ARCHIVE_URL=https://github.com/ahmadjamilofficial/imos/archive/refs/heads/main.zip"
set "INSTALL_DIR=%USERPROFILE%\imos"
set "SCRIPT_DIR=%~dp0"
if "%SCRIPT_DIR:~-1%"=="\" set "SCRIPT_DIR=%SCRIPT_DIR:~0,-1%"

echo.
echo %ORANGE% ========================================================%RESET%
echo %ORANGE%   IMOS INSTALLER%RESET%
echo %MUTED%   One command. One runtime. One reliable setup flow.%RESET%
echo %ORANGE% ========================================================%RESET%
echo.

call :step 1/9 Resolving repository source
if exist "%SCRIPT_DIR%\setup.py" if exist "%SCRIPT_DIR%\imos" (
    set "REPO_DIR=%SCRIPT_DIR%"
    call :ok Using current repository
    goto :resolve_python
)

set "REPO_DIR=%INSTALL_DIR%"
if exist "%REPO_DIR%\setup.py" if exist "%REPO_DIR%\imos" (
    where git >nul 2>nul
    if not errorlevel 1 (
        call :progress "Updating existing repository" git -C "%REPO_DIR%" pull --ff-only
        if errorlevel 1 goto :error
    ) else (
        call :ok Using existing installation; Git is unavailable for updates
    )
    goto :resolve_python
)

if exist "%REPO_DIR%" (
    echo %RED%[!] %REPO_DIR% exists but is not a valid IMOS installation.%RESET%
    echo %MUTED%    Move or rename that directory, then run the installer again.%RESET%
    goto :error
)

where git >nul 2>nul
if not errorlevel 1 (
    call :progress "Cloning IMOS repository" git clone "%REPO_URL%" "%REPO_DIR%"
    if errorlevel 1 goto :error
) else (
    call :progress "Downloading IMOS source archive" powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $zip=Join-Path $env:TEMP 'imos-main.zip'; $stage=Join-Path $env:TEMP 'imos-main-extract'; try { Invoke-WebRequest '%ARCHIVE_URL%' -OutFile $zip; if (Test-Path $stage) { Remove-Item $stage -Recurse -Force }; Expand-Archive $zip $stage -Force; New-Item -ItemType Directory -Path '%REPO_DIR%' -Force | Out-Null; Copy-Item (Join-Path $stage 'imos-main\*') '%REPO_DIR%' -Recurse -Force } finally { if (Test-Path $zip) { Remove-Item $zip -Force }; if (Test-Path $stage) { Remove-Item $stage -Recurse -Force } }"
    if errorlevel 1 goto :error
)

if not exist "%REPO_DIR%\setup.py" (
    echo %RED%[!] The downloaded repository does not contain setup.py.%RESET%
    goto :error
)

:resolve_python
call :step 2/9 Checking Python runtime
where py >nul 2>nul
if not errorlevel 1 (
    set "PY=py -3"
    goto :create_venv
)
where python >nul 2>nul
if not errorlevel 1 (
    set "PY=python"
    goto :create_venv
)
echo %RED%[!] Python 3.10 or newer is required. Install Python and enable Add Python to PATH.%RESET%
goto :error

:create_venv
call :ok Python launcher found
call :step 3/9 Preparing virtual environment
if not exist "%REPO_DIR%\venv\Scripts\python.exe" (
    call :progress "Creating virtual environment" %PY% -m venv "%REPO_DIR%\venv"
    if errorlevel 1 goto :error
) else (
    call :ok Reusing existing virtual environment
)
set "VENV=%REPO_DIR%\venv\Scripts\python.exe"
if not exist "%VENV%" (
    echo %RED%[!] Virtual environment Python was not created.%RESET%
    goto :error
)
set "IMOS_HOME=%REPO_DIR%"

call :step 4/9 Installing IMOS runtime
call :progress "Upgrading pip" "%VENV%" -m pip install --upgrade pip
if errorlevel 1 goto :error
call :progress "Installing project dependencies" "%VENV%" -m pip install -r "%REPO_DIR%\requirements.txt"
if errorlevel 1 goto :error
call :progress "Installing IMOS command" "%VENV%" -m pip install -e "%REPO_DIR%"
if errorlevel 1 goto :error

call :step 5/9 Installing Playwright browser runtime
call :progress "Installing Chromium for Playwright" "%VENV%" -m playwright install chromium
if errorlevel 1 goto :error

call :step 6/9 Preparing local configuration
if not exist "%REPO_DIR%\.env" (
    if exist "%REPO_DIR%\.env.example" (
        copy "%REPO_DIR%\.env.example" "%REPO_DIR%\.env" >nul
        if errorlevel 1 goto :error
        call :ok Created .env from template
    ) else (
        type nul > "%REPO_DIR%\.env"
        call :ok Created empty .env
    )
) else (
    call :ok Existing .env preserved
)
call :progress "Bootstrapping IMOS providers and services" "%VENV%" -c "import os; from pathlib import Path; from setup.bootstrap import initialize_imos_runtime, print_bootstrap_summary; s=initialize_imos_runtime(Path(os.environ['IMOS_HOME'])); print_bootstrap_summary(s)"
if errorlevel 1 goto :error

call :step 7/9 Installing global launcher
set "BIN_DIR=%USERPROFILE%\imos-bin"
if not exist "%BIN_DIR%" mkdir "%BIN_DIR%" >nul 2>nul
if not exist "%BIN_DIR%" (
    echo %RED%[!] Could not create launcher directory: %BIN_DIR%%RESET%
    goto :error
)
(
echo @echo off
echo "%VENV%" -m imos.cli %%*
) > "%BIN_DIR%\imos.cmd"
if errorlevel 1 goto :error
call :ok Installed launcher at "%BIN_DIR%\imos.cmd"

call :progress "Registering launcher directory in user PATH" powershell -NoProfile -ExecutionPolicy Bypass -Command "$bin='%BIN_DIR%'; $p=[Environment]::GetEnvironmentVariable('Path','User'); $items=@($p -split ';' | Where-Object { $_ }); if ($items -notcontains $bin) { [Environment]::SetEnvironmentVariable('Path', (($items + $bin) -join ';'), 'User') }"
if errorlevel 1 goto :error

call :step 8/9 Running guided setup checks
call :progress "Installing editor bridge config" "%VENV%" -m imos.cli mcp install
if errorlevel 1 goto :error
call :progress "Installing wake listener" "%VENV%" -m imos.cli wake install
if errorlevel 1 goto :error
call :progress "Checking runtime status" "%VENV%" -m imos.cli status
if errorlevel 1 goto :error

call :step 9/9 Optional first-time wizard
set "RUN_WIZARD=Y"
set /p RUN_WIZARD=Run IMOS setup wizard (models, services, integrations)? [Y/n]: 
if /I not "%RUN_WIZARD%"=="N" (
    call :progress "Running setup wizard" "%VENV%" -c "import os; from pathlib import Path; from setup.wizard import run_setup_wizard; home=Path(os.environ['IMOS_HOME']); run_setup_wizard(home, home, forced=True)"
    if errorlevel 1 goto :error
)

echo.
echo %GREEN% ========================================================%RESET%
echo %GREEN%   IMOS INSTALLATION COMPLETED%RESET%
echo %GREEN% ========================================================%RESET%
echo.
echo   Start IMOS:       imos
echo   Dashboard:        http://127.0.0.1:7070
echo   Services:         imos, then /services
echo   Add a model:      /model add ^<type^> ^<model-id^> [key] [base_url]
echo   Provider types:   /model types
echo   Repository:       %REPO_URL%
echo.
echo %MUTED%Close and reopen your terminal before running the imos command.%RESET%
echo.
pause
exit /b 0

:step
echo %ORANGE%[%~1] %~2 %~3 %~4 %~5 %~6 %~7 %~8 %~9%RESET%
exit /b 0

:ok
echo %GREEN%      OK - %*%RESET%
exit /b 0

:progress
setlocal
set "LABEL=%~1"
echo %ORANGE%      ... %LABEL%%RESET%
%2 %3 %4 %5 %6 %7 %8 %9
if errorlevel 1 (
    echo %RED%[!] %LABEL% failed. The installer will stop here.%RESET%
    endlocal
    exit /b 1
)
endlocal
echo %GREEN%      OK - %LABEL%%RESET%
exit /b 0

:error
echo.
echo %RED% ========================================================%RESET%
echo %RED%   INSTALLATION FAILED%RESET%
echo %MUTED%   No success message will be shown for an incomplete setup.%RESET%
echo %RED% ========================================================%RESET%
echo.
pause
exit /b 1
