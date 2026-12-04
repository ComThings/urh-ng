#!/usr/bin/env bash
# Build URH-NG on macOS (Apple Silicon or Intel): app bundle, DMG and wheel.
#
# Mirrors the macOS job of .github/workflows/ci.yml:
#   1. optionally install the SDR driver libraries with Homebrew (--deps)
#   2. create/refresh a virtualenv (.venv) with the build and runtime dependencies
#   3. compile the Cython/C++ extensions in place
#   4. report which native SDR backends were built
#   5. freeze with PyInstaller (data/pyinstaller_macos.spec) into pyinstaller/URH-NG.app
#   6. build the DMG and the wheel into dist/
#
# The app is built for the architecture of the Python interpreter (arm64 on Apple
# Silicon, x86_64 on Intel). It is not signed: on first start, right click the app ->
# Open, or run: xattr -dr com.apple.quarantine /Applications/URH-NG.app
#
# Usage: data/macos/build_macos.sh [options]
#   --deps        install Python 3.13 and the SDR libraries with Homebrew
#   --python EXE  Python interpreter for the venv (default: python3)
#   --clean       delete the venv, compiled extensions and previous outputs first
#   --run-tests   run pytest after compiling the extensions
#   --no-dmg      do not build the DMG
#   --no-wheel    do not build the wheel
#   --help, -h    show this help
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../.." && pwd)
VENV_DIR="$REPO_ROOT/.venv"
VENV_PY="$VENV_DIR/bin/python"
DIST_DIR="$REPO_ROOT/dist"
APP_DIR="$REPO_ROOT/pyinstaller/URH-NG.app"

PYTHON=python3
INSTALL_DEPS=0
CLEAN=0
RUN_TESTS=0
BUILD_DMG=1
BUILD_WHEEL=1

usage() {
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --deps) INSTALL_DEPS=1 ;;
        --python) PYTHON="$2"; shift ;;
        --python=*) PYTHON="${1#*=}" ;;
        --clean) CLEAN=1 ;;
        --run-tests) RUN_TESTS=1 ;;
        --no-dmg) BUILD_DMG=0 ;;
        --no-wheel) BUILD_WHEEL=0 ;;
        --help | -h) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

stage() { printf '\n\033[1;36m=== %s ===\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*" >&2; }
die() { printf '\033[1;31m[x] %s\033[0m\n' "$*" >&2; exit 1; }

[ "$(uname -s)" = "Darwin" ] || die "This script runs on macOS. On Linux use data/linux/build_linux.sh."
cd "$REPO_ROOT"

if [ $INSTALL_DEPS -eq 1 ]; then
    stage "Toolchain and SDR libraries (Homebrew)"
    xcode-select -p >/dev/null 2>&1 || die "Install the Xcode command line tools first: xcode-select --install"
    command -v brew >/dev/null 2>&1 || die "Homebrew not found, see https://brew.sh"
    brew install python@3.13 pkg-config libusb
    # Each formula separately: one that is missing or broken must not stop the others
    for formula in librtlsdr hackrf airspy libbladerf limesuite uhd libiio portaudio; do
        brew install "$formula" || warn "brew install $formula failed, skipping"
    done
    PYTHON="$(brew --prefix python@3.13)/bin/python3.13"
fi

if [ $CLEAN -eq 1 ]; then
    stage "Cleaning"
    rm -rf "$VENV_DIR" build pyinstaller urh_build "$DIST_DIR" urh.spec
    find src/urh/cythonext src/urh/dev/native/lib -maxdepth 1 \
        \( -name '*.so' -o -name '*.c' -o -name '*.cpp' -o -name '*.html' \) -delete
fi

stage "Python virtualenv ($PYTHON)"
command -v "$PYTHON" >/dev/null 2>&1 || die "$PYTHON not found (try --deps)"
if [ ! -x "$VENV_PY" ]; then
    "$PYTHON" -m venv "$VENV_DIR"
fi
export PATH="$VENV_DIR/bin:$PATH"
export VIRTUAL_ENV="$VENV_DIR"
"$VENV_PY" -m pip install --upgrade pip wheel
"$VENV_PY" -m pip install -r data/requirements.txt
"$VENV_PY" -m pip install pyinstaller pytest appdirs packaging build
# Sound card as SDR; needs portaudio (--deps), optional
"$VENV_PY" -m pip install pyaudio || warn "pyaudio not installed (brew install portaudio), sound card SDR disabled"

stage "Cython extensions"
# ExtensionHelper also looks for SDR libraries in /usr/local and /opt/homebrew
"$VENV_PY" src/urh/cythonext/build.py

stage "Native SDR backends"
PYTHONPATH="$REPO_ROOT/src" "$VENV_PY" data/check_native_backends.py ||
    warn "Some native SDR backends were not built: install their libraries (--deps) and rebuild"

if [ $RUN_TESTS -eq 1 ]; then
    stage "Tests"
    "$VENV_PY" -m pytest -q tests
fi

VERSION=$("$VENV_PY" src/urh/version.py | tr -d '[:space:]')
ARCH=$("$VENV_PY" -c 'import platform; print(platform.machine())')
mkdir -p "$DIST_DIR"

stage "PyInstaller (URH-NG.app)"
rm -rf pyinstaller urh_build
cp data/pyinstaller_macos.spec urh.spec
"$VENV_DIR/bin/pyinstaller" --clean --noconfirm --distpath ./pyinstaller --workpath ./urh_build urh.spec
rm -f urh.spec
[ -x "$APP_DIR/Contents/MacOS/urh" ] || die "PyInstaller did not produce $APP_DIR"

stage "Smoke test (urh --version, urh autoclose)"
"$APP_DIR/Contents/MacOS/urh" --version
QT_QPA_PLATFORM=offscreen "$APP_DIR/Contents/MacOS/urh" autoclose

if [ $BUILD_DMG -eq 1 ]; then
    stage "DMG"
    dmg_root="$REPO_ROOT/build/dmg"
    rm -rf "$dmg_root"
    mkdir -p "$dmg_root"
    cp -R "$APP_DIR" "$dmg_root/"
    # Drag-and-drop install target
    ln -s /Applications "$dmg_root/Applications"
    out="$DIST_DIR/URH-NG-$VERSION-macos-$ARCH.dmg"
    rm -f "$out"
    hdiutil create -volname URH-NG -srcfolder "$dmg_root" -ov -format UDZO "$out"
    echo "    $out"
fi

if [ $BUILD_WHEEL -eq 1 ]; then
    stage "Wheel"
    "$VENV_PY" -m pip wheel --no-deps --no-build-isolation -w "$DIST_DIR" .
fi

stage "Done"
ls -lh "$DIST_DIR"
