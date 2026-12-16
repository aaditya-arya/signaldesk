@echo off
setlocal
cd /d "%~dp0"
title Stop SignalDesk
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Stop-SignalDesk.ps1"
if errorlevel 1 (
    echo.
    echo SignalDesk could not fully stop. Review the error above.
    pause
    exit /b 1
)
timeout /t 5 >nul
