@echo off
setlocal
cd /d "%~dp0.."

echo ============================================================================
echo  Bitcask KV Storage Studio - Windows Installer Build Pipeline
echo ============================================================================
echo.

call "scripts\build_exe.bat"
if errorlevel 1 (
    echo [ERROR] Standalone executable build failed. Aborting installer build.
    exit /b 1
)

set "ISCC_PATH="

if exist "%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe" set "ISCC_PATH=%ProgramFiles(x86)%\Inno Setup 6\ISCC.exe"
if not defined ISCC_PATH if exist "%ProgramFiles%\Inno Setup 6\ISCC.exe" set "ISCC_PATH=%ProgramFiles%\Inno Setup 6\ISCC.exe"
if not defined ISCC_PATH if exist "%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe" set "ISCC_PATH=%LOCALAPPDATA%\Programs\Inno Setup 6\ISCC.exe"

if not defined ISCC_PATH (
    for /f "delims=" %%I in ('where ISCC.exe 2^>nul') do (
        if not defined ISCC_PATH set "ISCC_PATH=%%I"
    )
)

if not defined ISCC_PATH (
    echo.
    echo [NOTICE] Inno Setup 6 ^(ISCC.exe^) was not found on this machine.
    echo          Your standalone executable is already built and ready at:
    echo            dist\BitcaskKVStudio.exe
    echo          To compile the Windows Setup wizard ^(dist_installer\BitcaskKVStudio_Setup.exe^),
    echo          install Inno Setup 6 from: https://jrsoftware.org/isdl.php
    echo          and re-run scripts\build_installer.bat.
    endlocal
    exit /b 0
)

echo.
echo [Installer] Found Inno Setup compiler: "%ISCC_PATH%"
echo [Installer] Compiling installer\setup.iss...
"%ISCC_PATH%" "installer\setup.iss"
if errorlevel 1 (
    echo [ERROR] Inno Setup compilation failed.
    exit /b 1
)

echo.
echo [SUCCESS] Windows Installer created at: dist_installer\BitcaskKVStudio_Setup.exe
endlocal
exit /b 0
