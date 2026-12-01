@echo off
rem Run install_toolchain.ps1 from cmd. Options are forwarded, e.g. install_toolchain.cmd -PythonVersion 3.12
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0install_toolchain.ps1" %*
exit /b %ERRORLEVEL%
