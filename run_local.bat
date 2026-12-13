@echo off
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo [Bitcask Studio] Creating virtual environment...
    python -m venv .venv
    if errorlevel 1 (
        echo [ERROR] Failed to create virtual environment. Ensure Python 3.11+ is on PATH.
        pause
        exit /b 1
    )
    echo [Bitcask Studio] Installing runtime dependencies...
    ".venv\Scripts\python.exe" -m pip install --upgrade pip >nul
    ".venv\Scripts\python.exe" -m pip install -r requirements.txt
    if errorlevel 1 (
        echo [ERROR] Failed to install dependencies from requirements.txt.
        pause
        exit /b 1
    )
)

if not exist "assets\app_icon.ico" (
    echo [Bitcask Studio] Generating application icon...
    ".venv\Scripts\python.exe" scripts\generate_icon.py
)

echo [Bitcask Studio] Launching Bitcask KV Storage Studio...
".venv\Scripts\python.exe" -m src.main
endlocal
