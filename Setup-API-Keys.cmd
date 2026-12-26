@echo off
setlocal
cd /d "%~dp0"
if not exist ".env" copy /Y ".env.example" ".env" >nul
if not exist ".env" (
  echo Could not create .env. Move AI Orchestrator to a writable private folder.
  pause
  exit /b 1
)
echo Edit the private .env file. Enter your keys, model IDs and opt-ins.
echo Save the file and close Notepad. Never upload .env to GitHub.
start "" notepad.exe "%~dp0.env"
