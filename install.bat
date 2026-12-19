@echo off
setlocal EnableExtensions DisableDelayedExpansion
title IMOS Installer
set "IMOS_INSTALLER_URL=https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.ps1?cache=%RANDOM%%RANDOM%"
set "IMOS_INSTALLER_FILE=%TEMP%\imos-install-%RANDOM%-%RANDOM%.ps1"
echo.
echo   IMOS INSTALLER
echo   Preparing the PowerShell setup engine...
echo.
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; $installerParams=@{}; if ($env:IMOS_SKIP_WIZARD -eq '1') { $installerParams.SkipWizard=$true }; if ($env:IMOS_SKIP_BROWSER -eq '1') { $installerParams.SkipBrowserInstall=$true }; if ($env:IMOS_INSTALL_DIR) { $installerParams.InstallDir=$env:IMOS_INSTALL_DIR }; try { Invoke-WebRequest -UseBasicParsing -Uri '%IMOS_INSTALLER_URL%' -OutFile '%IMOS_INSTALLER_FILE%'; & '%IMOS_INSTALLER_FILE%' @installerParams; exit $LASTEXITCODE } catch { Write-Host ('[ERROR] ' + $_.Exception.Message) -ForegroundColor Red; exit 1 }"
set "IMOS_INSTALLER_EXIT=%ERRORLEVEL%"
if exist "%IMOS_INSTALLER_FILE%" del /q "%IMOS_INSTALLER_FILE%" >nul 2>nul
exit /b %IMOS_INSTALLER_EXIT%
