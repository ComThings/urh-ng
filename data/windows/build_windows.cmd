@echo off
rem Run build_windows.ps1 from cmd. Options are forwarded, e.g. build_windows.cmd -Clean
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
