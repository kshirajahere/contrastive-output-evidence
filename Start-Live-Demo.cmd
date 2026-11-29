@echo off
setlocal
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
    python -m demo --live %*
) else (
    py -3 -m demo --live %*
)
if errorlevel 1 pause
