<#
.SYNOPSIS
    Install the toolchain needed to build URH-NG on Windows (x64).

.DESCRIPTION
    Uses winget to install, if missing:
      - Python 3.13 (x64)
      - Visual Studio 2022 Build Tools with the "Desktop development with C++" workload
        (MSVC v143, Windows SDK) -- required to compile the Cython/C++ extensions
      - Inno Setup 6 -- required to build the .exe installer
      - Git
    Each component is detected first and skipped when already present.

.PARAMETER PythonVersion
    Python minor version to install (default 3.13, the version used by CI).

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File data\windows\install_toolchain.ps1
#>
[CmdletBinding()]
param(
    [string]$PythonVersion = "3.13"
)

$ErrorActionPreference = "Stop"

function Test-Command {
    <#
    .SYNOPSIS
        Return $true when a command is resolvable on PATH.
    .PARAMETER Name
        Command name to look up.
    #>
    param([string]$Name)
    return [bool](Get-Command $Name -ErrorAction SilentlyContinue)
}

function Install-WingetPackage {
    <#
    .SYNOPSIS
        Install a package with winget, accepting agreements non-interactively.
    .PARAMETER Id
        Exact winget package id.
    .PARAMETER ExtraArgs
        Additional winget arguments (e.g. --override).
    #>
    param([string]$Id, [string[]]$ExtraArgs = @())
    Write-Host "==> winget install $Id" -ForegroundColor Cyan
    $wingetArgs = @("install", "--id", $Id, "--exact", "--source", "winget",
        "--accept-package-agreements", "--accept-source-agreements") + $ExtraArgs
    & winget @wingetArgs
    # -1978335189 = APPINSTALLER_CLI_ERROR_UPDATE_NOT_APPLICABLE (already installed)
    if ($LASTEXITCODE -ne 0 -and $LASTEXITCODE -ne -1978335189) {
        throw "winget failed to install $Id (exit code $LASTEXITCODE)"
    }
}

function Test-PythonInstalled {
    <#
    .SYNOPSIS
        Return $true when the py launcher can start the requested Python version.
    .PARAMETER Version
        Python minor version, e.g. "3.13".
    #>
    param([string]$Version)
    if (-not (Test-Command "py")) { return $false }
    & py "-$Version" -c "import sys" 2>$null
    return ($LASTEXITCODE -eq 0)
}

function Test-MsvcInstalled {
    <#
    .SYNOPSIS
        Return $true when a Visual Studio instance with the x64 C++ tools is installed.
    #>
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (-not (Test-Path $vswhere)) { return $false }
    $path = & $vswhere -latest -products * `
        -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 `
        -property installationPath
    return [bool]$path
}

function Get-InnoSetupCompiler {
    <#
    .SYNOPSIS
        Return the path of ISCC.exe, or $null when Inno Setup 6 is not installed.
    #>
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    return $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

if (-not (Test-Command "winget")) {
    throw "winget not found. Install 'App Installer' from the Microsoft Store first."
}

# Python
if (Test-PythonInstalled $PythonVersion) {
    Write-Host "[ok] Python $PythonVersion already installed" -ForegroundColor Green
} else {
    Install-WingetPackage "Python.Python.$PythonVersion"
}

# MSVC Build Tools (C++ workload + Windows SDK)
if (Test-MsvcInstalled) {
    Write-Host "[ok] MSVC C++ build tools already installed" -ForegroundColor Green
} else {
    Install-WingetPackage "Microsoft.VisualStudio.2022.BuildTools" @(
        "--override",
        "--wait --passive --add Microsoft.VisualStudio.Workload.VCTools --includeRecommended"
    )
}

# Inno Setup
if (Get-InnoSetupCompiler) {
    Write-Host "[ok] Inno Setup 6 already installed" -ForegroundColor Green
} else {
    Install-WingetPackage "JRSoftware.InnoSetup"
}

# Git
if (Test-Command "git") {
    Write-Host "[ok] Git already installed" -ForegroundColor Green
} else {
    Install-WingetPackage "Git.Git"
}

Write-Host ""
Write-Host "Toolchain ready. Open a new terminal so PATH changes apply, then run:" -ForegroundColor Green
Write-Host "    powershell -ExecutionPolicy Bypass -File data\windows\build_windows.ps1"
