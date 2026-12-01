@echo off
rem Run fetch_sdr_libs.ps1 from cmd. Options are forwarded, e.g. fetch_sdr_libs.cmd -Force
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0fetch_sdr_libs.ps1" %*
exit /b %ERRORLEVEL%
