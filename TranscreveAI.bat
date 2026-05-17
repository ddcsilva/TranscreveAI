@echo off
title TranscreveAI — Transcrição Local com Whisper
chcp 65001 > nul

cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo.
    echo  ERRO: Ambiente virtual nao encontrado.
    echo  Certifique-se de que a pasta .venv existe em: %~dp0
    echo.
    echo  Para criar o ambiente virtual, execute no PowerShell:
    echo    py -3.12 -m venv .venv
    echo    .venv\Scripts\pip install -e ".[dev,loopback]"
    echo.
    pause
    exit /b 1
)

echo  Iniciando TranscreveAI...
.venv\Scripts\python.exe -m app.main

if errorlevel 1 (
    echo.
    echo  TranscreveAI encerrou com erro (codigo: %errorlevel%).
    echo  Verifique os logs acima para mais detalhes.
    echo.
    pause
)
