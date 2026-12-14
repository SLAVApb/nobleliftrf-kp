@echo off
chcp 65001 >nul
cd /d "%~dp0"
set "KP_PYTHON=python"
if exist "%~dp0.venv\Scripts\python.exe" set "KP_PYTHON=%~dp0.venv\Scripts\python.exe"
"%KP_PYTHON%" -c "import openpyxl" >nul 2>nul
if errorlevel 1 (
  echo Для запуска нужны Python 3 и openpyxl. См. README.md.
  pause
  exit /b 1
)
"%KP_PYTHON%" app_server.py --open
if errorlevel 1 pause
