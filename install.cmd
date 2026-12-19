@echo off
setlocal EnableExtensions EnableDelayedExpansion
title IMOS Installer

rem Keep the legacy .cmd entry point aligned with the maintained Windows installer.
set "LOCAL_INSTALLER=%~dp0install.bat"
if exist "%LOCAL_INSTALLER%" (
    call "%LOCAL_INSTALLER%" %*
    exit /b !ERRORLEVEL!
)

set "INSTALLER=%TEMP%\imos-install-%RANDOM%-%RANDOM%.bat"
powershell.exe -NoLogo -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference='Stop'; Invoke-WebRequest -UseBasicParsing -Uri 'https://raw.githubusercontent.com/ahmadjamilofficial/imos/main/install.bat' -OutFile '%INSTALLER%'"
if errorlevel 1 (
    echo [ERROR] Could not download the official IMOS installer.
    exit /b 1
)
call "%INSTALLER%" %*
set "RESULT=!ERRORLEVEL!"
del "%INSTALLER%" >nul 2>nul
exit /b !RESULT!
