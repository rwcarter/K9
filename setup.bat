@echo off
cd /d "%~dp0"
for %%V in (3.14 3.13 3.12 3.11) do (
  py -%%V -c "" >nul 2>&1 && (
    py -%%V setup_k9.py
    pause
    exit /b
  )
)
python setup_k9.py || echo Python 3.11 to 3.14 is needed. Get it from https://www.python.org/downloads/
pause
