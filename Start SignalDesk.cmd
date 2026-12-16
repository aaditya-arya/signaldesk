@echo off
setlocal
cd /d "%~dp0"
title Start SignalDesk
powershell.exe -NoProfile -ExecutionPolicy Bypass -File "%~dp0tools\Start-SignalDesk.ps1" -OpenDashboard
if errorlevel 1 (
    echo.
    echo SignalDesk could not start. Review the error above and runtime\logs.
    pause
    exit /b 1
)
timeout /t 5 >nul
