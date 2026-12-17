@echo off
REM Alphafunds launcher for Windows.
REM First run: creates a virtual environment in .venv and installs the requirements
REM (a minute or two). Then it starts the app and opens http://localhost:8100
REM in your browser. Press Ctrl+C in this window to stop.
REM Extra arguments are passed through, e.g.:  start.bat --synthetic   or   start.bat --port 8200
cd /d "%~dp0"
if not exist ".venv\Scripts\python.exe" (
    echo Creating virtual environment in .venv ...
    py -3 -m venv .venv 2>nul || python -m venv .venv
)
if not exist ".venv\Scripts\python.exe" (
    echo Could not create a virtual environment. Is Python 3.11 or newer installed and on PATH?
    pause
    exit /b 1
)
if not exist ".venv\Scripts\installed.ok" (
    echo Installing requirements - the first time takes a minute or two ...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo Installing requirements failed - see the messages above, fix the problem and run start.bat again.
        pause
        exit /b 1
    )
    echo ok> ".venv\Scripts\installed.ok"
)
".venv\Scripts\python.exe" run.py %*
pause
