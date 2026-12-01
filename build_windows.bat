@echo off
rem One-click Windows build of URH-NG (double-click from Explorer, or run from cmd).
rem Installs the missing toolchain with winget, then builds the installer and the portable zip
rem into dist\. Options are forwarded to data\windows\build_windows.ps1, e.g.
rem     build_windows.bat -Clean -SkipInstaller
rem Set URH_NO_PAUSE=1 to skip the final pause (scripts, CI).
setlocal
cd /d "%~dp0"

echo === [1/2] Toolchain ===
call data\windows\install_toolchain.cmd
if errorlevel 1 goto :fail

rem Reload PATH from the registry so tools installed just now are found without a new terminal
for /f "usebackq delims=" %%P in (`powershell -NoProfile -Command "[Environment]::GetEnvironmentVariable('Path','Machine') + ';' + [Environment]::GetEnvironmentVariable('Path','User')"`) do set "PATH=%%P"

echo === [2/2] Build ===
call data\windows\build_windows.cmd %*
if errorlevel 1 goto :fail

echo.
echo Build succeeded. Outputs are in %~dp0dist
if not defined URH_NO_PAUSE (
    start "" "%~dp0dist"
    pause
)
exit /b 0

:fail
echo.
echo Build FAILED, see the messages above.
if not defined URH_NO_PAUSE pause
exit /b 1
