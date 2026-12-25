@echo off
setlocal
cd /d "%~dp0"
if not exist "venv\Scripts\python.exe" (
  echo Yuki: Python environment missing. See README.md.
  pause
  exit /b 1
)
"venv\Scripts\python.exe" -X utf8 main.py %*
if errorlevel 1 (
  echo Yuki: startup failed. Check logs.
  pause
  exit /b 1
)
