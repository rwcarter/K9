@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
  echo Run setup.bat first.
  pause
  exit /b
)
.venv\Scripts\python.exe -m houndmind --voice
pause
