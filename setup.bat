@echo off
setlocal EnableExtensions
title IMOS Setup
rem Legacy setup entry point; delegate to the maintained Windows installer.
call "%~dp0install.bat" %*
exit /b %ERRORLEVEL%
