@echo off
setlocal
cd /d "%~dp0"
if exist "%~dp0Slender-Coop-Launcher.exe" (
    start "" "%~dp0Slender-Coop-Launcher.exe"
    exit /b
)
if exist "%~dp0dist\Slender-Coop-Launcher.exe" (
    start "" "%~dp0dist\Slender-Coop-Launcher.exe"
    exit /b
)
where pyw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pyw.exe -3 "%~dp0launcher.py"
    exit /b
)
where pythonw.exe >nul 2>&1
if not errorlevel 1 (
    start "" pythonw.exe "%~dp0launcher.py"
    exit /b
)
where py.exe >nul 2>&1
if not errorlevel 1 (
    py.exe -3 "%~dp0launcher.py"
    if errorlevel 1 pause
    exit /b
)
where python.exe >nul 2>&1
if not errorlevel 1 (
    python.exe "%~dp0launcher.py"
    if errorlevel 1 pause
    exit /b
)
echo Python 3.10+ is required. Install it from https://www.python.org/downloads/windows/
echo Enable the Python launcher and Tcl/Tk during setup, then run this file again.
pause
