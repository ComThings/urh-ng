@echo off
rem Run URH-NG from the sources with the build venv, without rebuilding the installer.
rem Requires a previous build_windows.bat run (venv, Cython extensions and SDR libraries).
rem Arguments are forwarded to main.py.
setlocal
cd /d "%~dp0"

if not exist ".venv\Scripts\python.exe" (
    echo .venv not found. Run build_windows.bat once first.
    exit /b 1
)

rem main.py imports urh before adding src\ to sys.path
set "PYTHONPATH=%~dp0src"
".venv\Scripts\python.exe" src\urh\main.py %*
