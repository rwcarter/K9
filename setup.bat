@echo off
cd /d "%~dp0"
for %%V in (3.13 3.12 3.11) do (
  py -%%V -c "" >nul 2>&1 && (
    py -%%V setup_k9.py
    pause
    exit /b
  )
)
echo Python 3.11, 3.12 or 3.13 was not found. Get it from https://www.python.org/downloads/
pause
