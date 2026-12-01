# Building URH-NG on Windows (x64)

The scripts in this folder build URH-NG for Windows. The Windows job of `.github/workflows/ci.yml` runs the same
`fetch_sdr_libs.ps1` and `build_windows.ps1`, so a tagged release ships the same installer and portable zip as a local
build. Run them from any directory. They resolve the repository root themselves.

Each PowerShell script has a `.cmd` wrapper with the same name for `cmd` users. The wrappers forward all options and
return the script's exit code.

## One-click build

Double-click `build_windows.bat` at the repository root, or run it from `cmd`. It runs the toolchain step, reloads PATH
so freshly installed tools are found, builds everything, then opens `dist`. Options are forwarded to the build
(`build_windows.bat -Clean -SkipInstaller`). Set `URH_NO_PAUSE=1` to skip the final pause when calling it from a script.

## 1. Toolchain

```bat
data\windows\install_toolchain.cmd
```

PowerShell: `powershell -ExecutionPolicy Bypass -File data\windows\install_toolchain.ps1`

The script uses winget to install anything that is missing:

| Component | winget id | Used for |
|-----------|-----------|----------|
| Python 3.13 x64 | `Python.Python.3.13` | build venv, PyInstaller |
| VS 2022 Build Tools + C++ workload | `Microsoft.VisualStudio.2022.BuildTools` | MSVC v143 + Windows SDK for the Cython/C++ extensions |
| Inno Setup 6 | `JRSoftware.InnoSetup` | `.exe` installer (`data\inno.iss`) |
| Git | `Git.Git` | source checkout |

Open a new terminal afterwards so the PATH changes apply.

## 2. Build

```powershell
powershell -ExecutionPolicy Bypass -File data\windows\build_windows.ps1
```

| Option | Effect |
|--------|--------|
| `-Clean` | delete `.venv`, compiled extensions, SDR libs and previous outputs first |
| `-PythonVersion 3.12` | use another Python version from the `py` launcher |
| `-HarogicSdkDir <dir>` | enable Harogic: folder of the Harogic HTRA **Windows** SDK (`htra_api.h`, `htraapi.lib`, `htraapi.dll`) |
| `-SignalHoundSdkDir <dir>` | enable Signal Hound BB60: folder containing the x64 `bb_api.dll` |
| `-RunTests` | run `pytest tests` after compiling the extensions |
| `-SkipInstaller` | build the portable zip only |

Outputs:

- `pyinstaller\urh\`: portable application folder (`urh.exe`, `urh_debug.exe`, `urh_cli.exe`)
- `dist\URH-NG-<version>-x64-portable.zip`
- `dist\URH-NG-<version>-x64.exe`: installer

## SDR backends

`fetch_sdr_libs.ps1` fills `src\urh\dev\native\lib\shared` (git-ignored), and the build calls it automatically.
At compile time, `ExtensionHelper.py` builds a native backend for each SDR whose library and header it finds there.

| SDR | Source |
|-----|--------|
| HackRF, RTL-SDR, AirSpy, BladeRF, LimeSDR, PlutoSDR, USRP, SDRplay | [jopohl/sdrbuild v1.1](https://github.com/jopohl/sdrbuild/releases/tag/v1.1) `win-x64.zip` (same as CI) |
| HydraSDR | [hydrasdr-host v1.1.4](https://github.com/hydrasdr/hydrasdr-host/releases/tag/v1.1.4) prebuilt Windows x64 DLL + headers from the tag |
| Harogic | vendor Windows SDK, passed with `-HarogicSdkDir` (the PentHertz `Install_HTRA_SDK.zip` is Linux-only) |
| Signal Hound BB60 | vendor SDK `bb_api.dll`, passed with `-SignalHoundSdkDir` (loaded through ctypes, nothing to compile) |

Downloads are cached in `build\windows-deps`. Run `data\windows\fetch_sdr_libs.cmd -Force` to download them again.

The build prints the backend status (`data\check_native_backends.py`). Harogic, HydraSDR and SignalHound are optional,
so if one of them is missing the build still continues.

USB devices also need a WinUSB driver bound to them (for example with [Zadig](https://zadig.akeo.ie/)). The build
does not install drivers.
