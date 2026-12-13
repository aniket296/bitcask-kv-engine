@echo off
setlocal
cd /d "%~dp0.."

if not exist ".venv\Scripts\activate.bat" (
    echo [ERROR] Virtual environment not found at .venv\. Create it and install dependencies first.
    exit /b 1
)

call ".venv\Scripts\activate.bat"

echo [1/3] Running automated unit test suite (pytest)...
python -m pytest
if errorlevel 1 (
    echo [ERROR] Unit tests failed. Aborting executable build.
    exit /b 1
)

echo [2/3] Generating multi-resolution application icon...
python scripts\generate_icon.py
if errorlevel 1 (
    echo [ERROR] Icon generation failed.
    exit /b 1
)

echo [3/3] Building standalone Windows executable with PyInstaller...
pyinstaller --clean --noconfirm build_windows.spec
if errorlevel 1 (
    echo [ERROR] PyInstaller build failed.
    exit /b 1
)

if not exist "dist\BitcaskKVStudio.exe" (
    echo [ERROR] Expected output dist\BitcaskKVStudio.exe was not found.
    exit /b 1
)

echo.
echo [SUCCESS] Standalone executable ready: dist\BitcaskKVStudio.exe
endlocal
exit /b 0
