# Building URH-NG on macOS

`build_macos.sh` builds the URH-NG app bundle, a DMG and a wheel on macOS 12 or newer, on Apple Silicon (arm64) or
Intel (x86_64). The macOS job of `.github/workflows/ci.yml` runs the same script.

## One-command build

```bash
xcode-select --install      # once: compiler and SDK
./build_macos.sh
```

The root `build_macos.sh` runs `data/macos/build_macos.sh --deps`. `--deps` installs Python 3.13, `pkg-config`, `libusb`
and the SDR libraries with [Homebrew](https://brew.sh) (`librtlsdr hackrf airspy libbladerf limesuite uhd libiio
portaudio`). Then the script builds everything.

## Options

```bash
data/macos/build_macos.sh [options]
```

| Option | Effect |
|--------|--------|
| `--deps` | install Python and the SDR libraries with Homebrew first |
| `--python python3.12` | use another interpreter for the venv |
| `--clean` | delete `.venv`, compiled extensions and previous outputs first |
| `--run-tests` | run `pytest tests` after compiling the extensions |
| `--no-dmg` | do not build the DMG |
| `--no-wheel` | do not build the wheel |

Outputs:

- `pyinstaller/URH-NG.app`: the application
- `dist/URH-NG-<version>-macos-<arch>.dmg`: drag-and-drop installer
- `dist/urh_ng-<version>-cp3XX-cp3XX-macosx_<ver>_<arch>.whl`

The app is built for the architecture of the Python interpreter. To cover both, build once on Apple Silicon and once on
Intel (or with an x86_64 Python under Rosetta).

## Running

- DMG: open it and drag **URH-NG** to Applications. The build is not signed. On first start, right click the app and
  choose **Open**, or run `xattr -dr com.apple.quarantine /Applications/URH-NG.app`.
- From the sources: `PYTHONPATH=src .venv/bin/python src/urh/main.py`
- With pip: `pip install urh-ng`

## SDR backends

`ExtensionHelper.py` looks for SDR libraries in `/usr/local` (Intel Homebrew) and `/opt/homebrew` (Apple Silicon
Homebrew). It builds a native backend for each library it finds. The build prints the status
(`data/check_native_backends.py`). Missing backends are only a warning. PyInstaller bundles the libraries of the
compiled backends into the app.
