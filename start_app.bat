@echo off
REM Start the Solar RFI Agent (local Ollama + Streamlit). Double-click or run from a terminal.
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0scripts\run_app.ps1" %*
