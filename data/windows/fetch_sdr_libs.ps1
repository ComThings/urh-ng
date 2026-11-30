<#
.SYNOPSIS
    Populate src\urh\dev\native\lib\shared with the Windows x64 SDR driver libraries and headers.

.DESCRIPTION
    URH-NG compiles a native backend for each SDR whose import library and header are found in
    lib\shared (see src\urh\dev\native\ExtensionHelper.py). This script assembles that folder:
      - jopohl/sdrbuild win-x64 bundle: HackRF, RTL-SDR, AirSpy, BladeRF, LimeSDR, PlutoSDR,
        USRP, SDRplay (same bundle as CI)
      - HydraSDR: prebuilt hydrasdr.dll/.lib from hydrasdr-host releases, headers from the
        matching source tag
      - Harogic (optional): htraapi.dll/.lib/htra_api.h taken from a local Harogic Windows SDK
      - Signal Hound BB60 (optional): bb_api.dll taken from a local Signal Hound SDK

.PARAMETER HarogicSdkDir
    Folder of the Harogic HTRA Windows SDK. Searched recursively for htra_api.h, htraapi.lib
    and htraapi.dll. Harogic support is skipped when omitted.

.PARAMETER SignalHoundSdkDir
    Folder of the Signal Hound SDK. Searched recursively for the x64 bb_api.dll. Signal Hound
    support is skipped when omitted.

.PARAMETER Force
    Delete lib\shared and the download cache, then download everything again.
#>
[CmdletBinding()]
param(
    [string]$HarogicSdkDir = "",
    [string]$SignalHoundSdkDir = "",
    [switch]$Force
)

$ErrorActionPreference = "Stop"
$ProgressPreference = "SilentlyContinue"  # Invoke-WebRequest is very slow with the progress bar

$SdrBuildUrl = "https://github.com/jopohl/sdrbuild/releases/download/v1.1/win-x64.zip"
$HydraSdrVersion = "v1.1.4"
$HydraSdrUrl = "https://github.com/hydrasdr/hydrasdr-host/releases/download/$HydraSdrVersion/hydrasdr-host-tools-Windows-x64-$HydraSdrVersion.zip"
$HydraSdrHeaderUrl = "https://raw.githubusercontent.com/hydrasdr/hydrasdr-host/$HydraSdrVersion/libhydrasdr/src"

$RepoRoot = (Resolve-Path (Join-Path $PSScriptRoot "..\..")).Path
$SharedDir = Join-Path $RepoRoot "src\urh\dev\native\lib\shared"
$IncludeDir = Join-Path $SharedDir "include"
$CacheDir = Join-Path $RepoRoot "build\windows-deps"

function Get-CachedDownload {
    <#
    .SYNOPSIS
        Download a URL into the cache folder unless already present.
    .PARAMETER Url
        Source URL.
    .PARAMETER FileName
        File name inside the cache folder.
    .OUTPUTS
        Full path of the cached file.
    #>
    param([string]$Url, [string]$FileName)
    $dest = Join-Path $CacheDir $FileName
    if (-not (Test-Path $dest)) {
        Write-Host "    downloading $Url"
        Invoke-WebRequest -Uri $Url -OutFile $dest -UseBasicParsing
    }
    return $dest
}

function Find-SdkFile {
    <#
    .SYNOPSIS
        Find a file by name under an SDK folder, preferring x64 locations.
    .PARAMETER Root
        SDK root folder.
    .PARAMETER Name
        File name to look for.
    .OUTPUTS
        Full path of the best match, or $null.
    #>
    param([string]$Root, [string]$Name)
    $hits = Get-ChildItem -Path $Root -Recurse -File -Filter $Name -ErrorAction SilentlyContinue
    if (-not $hits) { return $null }
    $x64 = $hits | Where-Object { $_.FullName -match "x64|amd64|win64|x86_64" } | Select-Object -First 1
    if ($x64) { return $x64.FullName }
    return ($hits | Select-Object -First 1).FullName
}

if ($Force) {
    Remove-Item -Recurse -Force $SharedDir, $CacheDir -ErrorAction SilentlyContinue
}
New-Item -ItemType Directory -Force -Path $SharedDir, $IncludeDir, $CacheDir | Out-Null

# 1. sdrbuild bundle (same as CI)
Write-Host "==> sdrbuild bundle" -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $SharedDir "hackrf.dll"))) {
    $zip = Get-CachedDownload $SdrBuildUrl "sdrbuild-win-x64.zip"
    Expand-Archive -Path $zip -DestinationPath $SharedDir -Force
} else {
    Write-Host "    already extracted"
}

# 2. HydraSDR. Its libusb-1.0.dll is newer than the sdrbuild one and stays ABI compatible,
#    so it replaces it.
Write-Host "==> HydraSDR $HydraSdrVersion" -ForegroundColor Cyan
if (-not (Test-Path (Join-Path $SharedDir "hydrasdr.dll"))) {
    $zip = Get-CachedDownload $HydraSdrUrl "hydrasdr-$HydraSdrVersion-win-x64.zip"
    $tmp = Join-Path $CacheDir "hydrasdr"
    Expand-Archive -Path $zip -DestinationPath $tmp -Force
    foreach ($f in @("hydrasdr.dll", "hydrasdr.lib", "libusb-1.0.dll")) {
        $src = Get-ChildItem -Path $tmp -Recurse -File -Filter $f | Select-Object -First 1
        if (-not $src) { throw "$f missing from $zip" }
        Copy-Item $src.FullName $SharedDir -Force
    }
    # chydrasdr.pxd includes "libhydrasdr/hydrasdr.h"
    $hdrDir = Join-Path $IncludeDir "libhydrasdr"
    New-Item -ItemType Directory -Force -Path $hdrDir | Out-Null
    foreach ($h in @("hydrasdr.h", "hydrasdr_commands.h")) {
        $cached = Get-CachedDownload "$HydraSdrHeaderUrl/$h" "hydrasdr-$HydraSdrVersion-$h"
        Copy-Item $cached (Join-Path $hdrDir $h) -Force
    }
} else {
    Write-Host "    already installed"
}

# 3. Harogic (optional, vendor SDK)
Write-Host "==> Harogic HTRA" -ForegroundColor Cyan
if ($HarogicSdkDir) {
    if (-not (Test-Path $HarogicSdkDir)) { throw "Harogic SDK folder not found: $HarogicSdkDir" }
    $header = Find-SdkFile $HarogicSdkDir "htra_api.h"
    $lib = Find-SdkFile $HarogicSdkDir "htraapi.lib"
    $dll = Find-SdkFile $HarogicSdkDir "htraapi.dll"
    if (-not ($header -and $lib -and $dll)) {
        throw "Harogic SDK must contain htra_api.h, htraapi.lib and htraapi.dll (found: $header, $lib, $dll)"
    }
    Copy-Item $header $IncludeDir -Force
    Copy-Item $lib $SharedDir -Force
    # htraapi.dll ships with its runtime dependencies in the same folder
    Get-ChildItem -Path (Split-Path $dll) -File -Filter "*.dll" | ForEach-Object {
        if (-not (Test-Path (Join-Path $SharedDir $_.Name)) -or $_.Name -eq "htraapi.dll") {
            Copy-Item $_.FullName $SharedDir -Force
        }
    }
    Write-Host "    installed from $HarogicSdkDir"
} else {
    Write-Host "    skipped (pass -HarogicSdkDir <Harogic Windows SDK folder> to enable)"
}

# 4. Signal Hound BB60 (optional, loaded at runtime through ctypes, nothing to compile)
Write-Host "==> Signal Hound BB60" -ForegroundColor Cyan
if ($SignalHoundSdkDir) {
    if (-not (Test-Path $SignalHoundSdkDir)) { throw "Signal Hound SDK folder not found: $SignalHoundSdkDir" }
    $dll = Find-SdkFile $SignalHoundSdkDir "bb_api.dll"
    if (-not $dll) { throw "bb_api.dll not found under $SignalHoundSdkDir" }
    Copy-Item $dll $SharedDir -Force
    Write-Host "    installed $dll"
} else {
    Write-Host "    skipped (pass -SignalHoundSdkDir <Signal Hound SDK folder> to enable)"
}

Write-Host "SDR libraries ready in $SharedDir" -ForegroundColor Green
