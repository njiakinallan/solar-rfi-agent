@echo off
REM Install the Solar RFI Agent (Python venv + dependencies + Ollama checks).
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\install.ps1" %*
pause
