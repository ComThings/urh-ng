<#
.SYNOPSIS
    Build URH-NG for Windows x64: portable folder + zip, and an Inno Setup installer.

.DESCRIPTION
    Mirrors the Windows job of .github/workflows/ci.yml:
      1. create/refresh a virtualenv (.venv) with the build and runtime dependencies
      2. fetch the SDR driver libraries into src\urh\dev\native\lib\shared
      3. compile the Cython/C++ extensions in place with MSVC
      4. report which native SDR backends were built
      5. freeze with PyInstaller (data\pyinstaller_helper.py)
      6. smoke-test urh_debug.exe, zip the portable folder, compile data\inno.iss

    Outputs:
      pyinstaller\urh\                          portable application folder
      dist\URH-NG-<version>-x64-portable.zip    portable archive
      dist\Universal.Radio.Hacker-<version>-x64.exe  installer

.PARAMETER PythonVersion
    Python version passed to the py launcher (default 3.13).

.PARAMETER HarogicSdkDir
    Harogic HTRA Windows SDK folder, forwarded to fetch_sdr_libs.ps1.

.PARAMETER SignalHoundSdkDir
    Signal Hound SDK folder, forwarded to fetch_sdr_libs.ps1.

.PARAMETER Clean
    Delete the venv, compiled extensions, SDR libraries and previous outputs first.

.PARAMETER SkipInstaller
    Do not build the Inno Setup installer.

.PARAMETER RunTests
    Run the pytest suite after compiling the extensions.

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File data\windows\build_windows.ps1

.EXAMPLE
    powershell -ExecutionPolicy Bypass -File data\windows\build_windows.ps1 -Clean -HarogicSdkDir C:\SDK\HTRA
#>
[CmdletBinding()]
param(
    [string]$PythonVersion = "3.13",
    [string]$HarogicSdkDir = "",
    [string]$SignalHoundSdkDir = "",
    [switch]$Clean,
    [switch]$SkipInstaller,
    [switch]$RunTests
)

$ErrorActionPreference = "Stop"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$VenvDir = Join-Path $RepoRoot ".venv"
$VenvPython = Join-Path $VenvDir "Scripts\python.exe"
$DistDir = Join-Path $RepoRoot "dist"

function Invoke-Step {
    <#
    .SYNOPSIS
        Run a native command and stop the build when it fails.
    .PARAMETER Exe
        Executable to run.
    .PARAMETER Arguments
        Arguments passed to the executable.
    #>
    param([string]$Exe, [string[]]$Arguments)
    & $Exe @Arguments
    if ($LASTEXITCODE -ne 0) {
        throw "'$Exe $($Arguments -join ' ')' failed with exit code $LASTEXITCODE"
    }
}

function Write-Stage {
    <#
    .SYNOPSIS
        Print a build stage banner.
    .PARAMETER Text
        Stage description.
    #>
    param([string]$Text)
    Write-Host ""
    Write-Host "=== $Text ===" -ForegroundColor Cyan
}

function Get-InnoSetupCompiler {
    <#
    .SYNOPSIS
        Return the path of ISCC.exe, or $null when Inno Setup 6 is not installed.
    #>
    $onPath = Get-Command "iscc" -ErrorAction SilentlyContinue
    if ($onPath) { return $onPath.Source }
    $candidates = @(
        (Join-Path ${env:ProgramFiles(x86)} "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:ProgramFiles "Inno Setup 6\ISCC.exe"),
        (Join-Path $env:LOCALAPPDATA "Programs\Inno Setup 6\ISCC.exe")
    )
    return $candidates | Where-Object { Test-Path $_ } | Select-Object -First 1
}

function Remove-BuildDir {
    <#
    .SYNOPSIS
        Delete build folders, retrying while files are briefly locked, and fail if one remains.
    .DESCRIPTION
        Fresh executables are often held for a few seconds by antivirus scans or Explorer.
        A leftover pyinstaller folder makes pyinstaller_helper.py fail with FileExistsError.
    .PARAMETER Paths
        Folders to delete; missing ones are ignored.
    #>
    param([string[]]$Paths)
    foreach ($path in $Paths) {
        for ($attempt = 1; (Test-Path $path) -and $attempt -le 10; $attempt++) {
            Remove-Item -Recurse -Force -ErrorAction SilentlyContinue $path
            if (Test-Path $path) { Start-Sleep -Seconds 2 }
        }
        if (Test-Path $path) {
            throw "Cannot delete '$path': a file is in use. Close URH and any Explorer window on it, then retry."
        }
    }
}

Push-Location $RepoRoot
try {
    if ($Clean) {
        Write-Stage "Cleaning"
        Remove-BuildDir @($VenvDir, "build", "pyinstaller", "urh_build", "urh_debug_build", "urh_cli_build", $DistDir)
        Get-ChildItem -Path "src\urh" -Recurse -Include "*.pyd", "*.cpp", "*.c" -File |
            Where-Object { $_.DirectoryName -match "cythonext|dev\\native\\lib" } |
            Remove-Item -Force
        Get-ChildItem -Path . -Filter "*.spec" -File | Remove-Item -Force
    }

    Write-Stage "Python virtualenv ($PythonVersion)"
    if (-not (Test-Path $VenvPython)) {
        Invoke-Step "py" @("-$PythonVersion", "-m", "venv", $VenvDir)
    }
    # pyinstaller_helper.py calls "pyinstaller" through the shell, so the venv must be on PATH
    $env:PATH = (Join-Path $VenvDir "Scripts") + [IO.Path]::PathSeparator + $env:PATH
    $env:VIRTUAL_ENV = $VenvDir
    Invoke-Step $VenvPython @("-m", "pip", "install", "--upgrade", "pip", "wheel")
    Invoke-Step $VenvPython @("-m", "pip", "install", "-r", "data\requirements.txt")
    Invoke-Step $VenvPython @("-m", "pip", "install", "pywin32", "pyaudio", "pyinstaller",
        "pytest", "appdirs", "packaging")

    Write-Stage "SDR driver libraries"
    $fetchArgs = @{}
    if ($HarogicSdkDir) { $fetchArgs["HarogicSdkDir"] = $HarogicSdkDir }
    if ($SignalHoundSdkDir) { $fetchArgs["SignalHoundSdkDir"] = $SignalHoundSdkDir }
    & (Join-Path $PSScriptRoot "fetch_sdr_libs.ps1") @fetchArgs

    Write-Stage "Cython extensions (MSVC)"
    # setuptools locates MSVC through vswhere; no Developer Prompt needed.
    # VsDevCmd.bat runs "vswhere.exe" from its own folder, which fails when
    # NoDefaultCurrentDirectoryInExePath is set; the error text then corrupts the
    # vcvarsall output setuptools parses ("Unable to find a compatible Visual Studio").
    Remove-Item Env:\NoDefaultCurrentDirectoryInExePath -ErrorAction SilentlyContinue
    Invoke-Step $VenvPython @("src\urh\cythonext\build.py")

    Write-Stage "Native SDR backends"
    $env:PYTHONPATH = Join-Path $RepoRoot "src"
    Invoke-Step $VenvPython @("data\check_native_backends.py")

    if ($RunTests) {
        Write-Stage "Tests"
        Invoke-Step $VenvPython @("-m", "pytest", "-q", "tests")
    }
    Remove-Item Env:\PYTHONPATH

    Write-Stage "PyInstaller"
    Remove-BuildDir @("pyinstaller", "urh_build", "urh_debug_build", "urh_cli_build")
    Invoke-Step $VenvPython @("data\pyinstaller_helper.py")
    if (-not (Test-Path "pyinstaller\urh\urh.exe")) {
        throw "PyInstaller did not produce pyinstaller\urh\urh.exe"
    }

    Write-Stage "Smoke test (urh_debug.exe autoclose)"
    Push-Location "pyinstaller\urh"
    try {
        Invoke-Step ".\urh_debug.exe" @("autoclose")
    } finally {
        Pop-Location
    }

    $version = (& $VenvPython "src\urh\version.py").Trim()
    New-Item -ItemType Directory -Force -Path $DistDir | Out-Null

    Write-Stage "Portable zip"
    $zip = Join-Path $DistDir "URH-NG-$version-x64-portable.zip"
    Remove-Item -Force -ErrorAction SilentlyContinue $zip
    Compress-Archive -Path "pyinstaller\urh" -DestinationPath $zip
    Write-Host "    $zip"

    if (-not $SkipInstaller) {
        Write-Stage "Inno Setup installer"
        $iscc = Get-InnoSetupCompiler
        if (-not $iscc) {
            throw "ISCC.exe not found. Run data\windows\install_toolchain.ps1 or pass -SkipInstaller."
        }
        Invoke-Step $iscc @("/dMyAppVersion=$version", "/dArch=x64", "data\inno.iss")
    }

    Write-Stage "Done"
    Get-ChildItem $DistDir | ForEach-Object { Write-Host "    $($_.FullName)" }
} finally {
    Pop-Location
}
