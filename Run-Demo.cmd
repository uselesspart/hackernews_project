@echo off
setlocal
cd /d "%~dp0"
set PYTHONUTF8=1
if exist "venv\Scripts\python.exe" (
  "venv\Scripts\python.exe" main.py --open-browser %*
) else (
  python main.py --open-browser %*
)
if errorlevel 1 pause
