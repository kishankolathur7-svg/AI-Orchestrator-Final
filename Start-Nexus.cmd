@echo off
setlocal
cd /d "%~dp0"
if exist ".venv\Scripts\python.exe" (
  ".venv\Scripts\python.exe" app.py %*
) else (
  python app.py %*
)
if errorlevel 1 (
  echo.
  echo AI Orchestrator could not start. Check Python installation and port 8765.
  pause
)
