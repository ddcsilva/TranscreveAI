@echo off
setlocal
title TranscreveAI
chcp 65001 > nul
cd /d "%~dp0" || exit /b 1

set "args=-m app.main"
if /i "%~1"=="--check" set "args=scripts\verify_env.py"
where uv.exe >nul 2>&1
if not errorlevel 1 (
    uv.exe run --locked --extra loopback python %args%
) else if exist ".venv\Scripts\python.exe" (
    ".venv\Scripts\python.exe" %args%
) else (
    echo Instale o uv ou configure a .venv conforme docs\setup.md.
    if /i not "%~1"=="--check" pause
    exit /b 1
)
set "result=%errorlevel%"
if not "%result%"=="0" if /i not "%~1"=="--check" pause
exit /b %result%
