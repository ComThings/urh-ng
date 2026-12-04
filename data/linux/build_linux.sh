#!/usr/bin/env bash
# Build URH-NG on Linux and package it for distribution.
#
# Steps (each package format reuses the same PyInstaller tree):
#   1. create/refresh a virtualenv (.venv) with the build and runtime dependencies
#   2. compile the Cython/C++ extensions in place (native SDR backends are compiled
#      for every driver library found on this system)
#   3. report which native SDR backends were built
#   4. optionally run the test suite
#   5. freeze with PyInstaller (data/pyinstaller_helper.py) and smoke-test the result
#   6. build the requested packages into dist/
#
# Usage: data/linux/build_linux.sh [options] [targets]
#
# Targets (default: all):
#   --portable     dist/URH-NG-<version>-linux-<arch>.tar.gz   (unpack and run ./urh)
#   --appimage     dist/URH-NG-<version>-<arch>.AppImage       (single file, any distro)
#   --deb          dist/urh-ng_<version>_<debarch>.deb          (Debian, Kali, Ubuntu)
#   --rpm          dist/urh-ng-<version>-1.<arch>.rpm           (Fedora, openSUSE, RHEL)
#   --wheel        dist/urh_ng-<version>-<python>-linux_<arch>.whl (this machine only)
#   --sdist        dist/urh_ng-<version>.tar.gz                 (source distribution)
#   --all          every target above; a target whose tool is missing is skipped
#   --none         only build the venv and the extensions (development setup)
#
# Options:
#   --python EXE            Python interpreter for the venv (default: python3)
#   --system-site-packages  let the venv see the distribution's packages, to use the
#                           system PyQt6 (python3-pyqt6) where no PyQt6 wheel exists
#                           (riscv64, armhf, ...)
#   --clean                 delete the venv, compiled extensions and previous outputs first
#   --run-tests             run pytest after compiling the extensions
#   --strict-backends       fail when a common native SDR backend could not be built
#   --help, -h              show this help
#
# Environment:
#   APPIMAGETOOL   path to appimagetool; downloaded into build/tools when not set
set -euo pipefail

SCRIPT_DIR=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
REPO_ROOT=$(cd "$SCRIPT_DIR/../.." && pwd)
VENV_DIR="$REPO_ROOT/.venv"
VENV_PY="$VENV_DIR/bin/python"
DIST_DIR="$REPO_ROOT/dist"
FROZEN_DIR="$REPO_ROOT/pyinstaller/urh"
STAGING_DIR="$REPO_ROOT/build/linux-packaging"
TOOLS_DIR="$REPO_ROOT/build/tools"

PYTHON=python3
SYSTEM_SITE=0
CLEAN=0
RUN_TESTS=0
STRICT_BACKENDS=0
TARGETS=()
TARGETS_EXPLICIT=0

usage() {
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --python) PYTHON="$2"; shift ;;
        --python=*) PYTHON="${1#*=}" ;;
        --system-site-packages) SYSTEM_SITE=1 ;;
        --clean) CLEAN=1 ;;
        --run-tests) RUN_TESTS=1 ;;
        --strict-backends) STRICT_BACKENDS=1 ;;
        --portable | --appimage | --deb | --rpm | --wheel | --sdist)
            TARGETS+=("${1#--}"); TARGETS_EXPLICIT=1 ;;
        --all) TARGETS=(portable appimage deb rpm wheel sdist); TARGETS_EXPLICIT=0 ;;
        --none) TARGETS=(); TARGETS_EXPLICIT=1 ;;
        --help | -h) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done
if [ ${#TARGETS[@]} -eq 0 ] && [ $TARGETS_EXPLICIT -eq 0 ]; then
    TARGETS=(portable appimage deb rpm wheel sdist)
fi

stage() { printf '\n\033[1;36m=== %s ===\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*" >&2; }
die() { printf '\033[1;31m[x] %s\033[0m\n' "$*" >&2; exit 1; }
want() { local t; for t in "${TARGETS[@]}"; do [ "$t" = "$1" ] && return 0; done; return 1; }

# A requested target whose tool is missing: fail when it was asked for by name,
# skip it with a warning under --all.
missing_tool() {
    if [ $TARGETS_EXPLICIT -eq 1 ]; then
        die "$1"
    fi
    warn "$1 -- skipping"
}

needs_frozen() { want portable || want appimage || want deb || want rpm; }

cd "$REPO_ROOT"

if [ $CLEAN -eq 1 ]; then
    stage "Cleaning"
    rm -rf "$VENV_DIR" build pyinstaller urh_build urh_debug_build urh_cli_build "$DIST_DIR" ./*.spec
    find src/urh/cythonext src/urh/dev/native/lib -maxdepth 1 \
        \( -name '*.so' -o -name '*.c' -o -name '*.cpp' -o -name '*.html' \) -delete
fi

stage "Python virtualenv ($PYTHON)"
command -v "$PYTHON" >/dev/null 2>&1 || die "$PYTHON not found. Run data/linux/install_deps.sh first."
"$PYTHON" -c 'import sys; sys.exit(sys.version_info < (3, 9))' || die "Python 3.9 or newer is required"
if [ ! -x "$VENV_PY" ]; then
    venv_args=()
    [ $SYSTEM_SITE -eq 1 ] && venv_args+=(--system-site-packages)
    "$PYTHON" -m venv "${venv_args[@]}" "$VENV_DIR" ||
        die "Cannot create the venv. On Debian/Kali/Ubuntu: sudo apt install python3-venv python3-dev"
elif [ $SYSTEM_SITE -eq 1 ] && ! grep -q 'include-system-site-packages = true' "$VENV_DIR/pyvenv.cfg"; then
    warn "The existing .venv does not see the system packages: rerun with --clean to recreate it"
fi
# pyinstaller_helper.py runs "pyinstaller" through the shell: the venv must be first on PATH
export PATH="$VENV_DIR/bin:$PATH"
export VIRTUAL_ENV="$VENV_DIR"
"$VENV_PY" -m pip install --upgrade pip wheel
if [ $SYSTEM_SITE -eq 1 ] && "$VENV_PY" -c 'import PyQt6.QtWidgets' 2>/dev/null; then
    # Keep the distribution's PyQt6: a pip install would try to build it from source
    grep -v '^PyQt6' data/requirements.txt >"$VENV_DIR/requirements-nopyqt.txt"
    "$VENV_PY" -m pip install -r "$VENV_DIR/requirements-nopyqt.txt"
else
    "$VENV_PY" -m pip install -r data/requirements.txt
fi
"$VENV_PY" -m pip install pyinstaller pytest appdirs packaging build

stage "Cython extensions"
"$VENV_PY" src/urh/cythonext/build.py

stage "Native SDR backends"
if PYTHONPATH="$REPO_ROOT/src" "$VENV_PY" data/check_native_backends.py; then
    :
elif [ $STRICT_BACKENDS -eq 1 ]; then
    die "Some native SDR backends are missing (--strict-backends)"
else
    warn "Some native SDR backends were not built: install their -dev packages"
    warn "(data/linux/install_deps.sh --sdr) and rebuild to include them."
fi

if [ $RUN_TESTS -eq 1 ]; then
    stage "Tests"
    if command -v xvfb-run >/dev/null 2>&1 && [ -z "${DISPLAY:-}${WAYLAND_DISPLAY:-}" ]; then
        xvfb-run -a "$VENV_PY" -m pytest -q tests
    else
        "$VENV_PY" -m pytest -q tests
    fi
fi

VERSION=$("$VENV_PY" src/urh/version.py | tr -d '[:space:]')
ARCH=$(uname -m)
mkdir -p "$DIST_DIR"

if needs_frozen; then
    stage "PyInstaller"
    rm -rf pyinstaller urh_build urh_debug_build urh_cli_build
    "$VENV_PY" data/pyinstaller_helper.py
    [ -x "$FROZEN_DIR/urh" ] || die "PyInstaller did not produce $FROZEN_DIR/urh"

    stage "Smoke test (urh --version, urh autoclose)"
    "$FROZEN_DIR/urh" --version
    # offscreen: no display needed (CI, SSH); the GUI still starts and quits after 1 s
    QT_QPA_PLATFORM=offscreen "$FROZEN_DIR/urh" autoclose
    "$FROZEN_DIR/urh_cli" --help >/dev/null
fi

# Highest GLIBC symbol version referenced by the frozen tree: the oldest glibc it runs on
# (empty when it cannot be found; objdump fails on non-ELF files, which must not stop the build)
glibc_requirement() {
    {
        find "$FROZEN_DIR" -type f \( -name '*.so*' -o -perm -u+x \) -print0 |
            xargs -0 objdump -T 2>/dev/null |
            grep -o 'GLIBC_[0-9][0-9.]*' | sed 's/GLIBC_//' | sort -uV | tail -n 1
    } || true
}

# Install the frozen tree under <root>/opt/urh-ng with launchers, desktop entry and icons.
# Used by the .deb and .rpm packages, which share the same filesystem layout.
stage_system_tree() {
    local root="$1"
    rm -rf "$root"
    mkdir -p "$root/opt" "$root/usr/bin" "$root/usr/share/applications" \
        "$root/usr/share/icons/hicolor/512x512/apps" "$root/usr/share/icons/hicolor/scalable/apps" \
        "$root/usr/share/doc/urh-ng"
    cp -a "$FROZEN_DIR" "$root/opt/urh-ng"
    # urh-ng names: Debian/Kali ship upstream URH as /usr/bin/urh, keep both installable
    ln -s /opt/urh-ng/urh "$root/usr/bin/urh-ng"
    ln -s /opt/urh-ng/urh_cli "$root/usr/bin/urh-ng-cli"
    tr -d '\r' <data/linux/urh-ng.desktop >"$root/usr/share/applications/urh-ng.desktop"
    cp data/icons/appicon.png "$root/usr/share/icons/hicolor/512x512/apps/urh-ng.png"
    cp data/icons/appicon.svg "$root/usr/share/icons/hicolor/scalable/apps/urh-ng.svg"
    cp LICENSE "$root/usr/share/doc/urh-ng/copyright"
    tr -d '\r' <CHANGELOG.md >"$root/usr/share/doc/urh-ng/CHANGELOG.md"
    # Standard modes whatever the umask (0755 directories/executables, 0644 files)
    chmod -R u+rwX,go+rX,go-w "$root"
}

if want portable; then
    stage "Portable archive"
    name="URH-NG-$VERSION-linux-$ARCH"
    rm -rf "${STAGING_DIR:?}/$name"
    mkdir -p "$STAGING_DIR"
    cp -a "$FROZEN_DIR" "$STAGING_DIR/$name"
    cp data/icons/appicon.png "$STAGING_DIR/$name/urh-ng.png"
    tr -d '\r' <data/linux/urh-ng.desktop >"$STAGING_DIR/$name/urh-ng.desktop"
    cp LICENSE "$STAGING_DIR/$name/LICENSE"
    chmod -R u+rwX,go+rX,go-w "$STAGING_DIR/$name"
    tar --owner=0 --group=0 --numeric-owner -C "$STAGING_DIR" -czf "$DIST_DIR/$name.tar.gz" "$name"
    echo "    $DIST_DIR/$name.tar.gz"
fi

if want appimage; then
    stage "AppImage"
    case "$ARCH" in
        x86_64 | aarch64 | i686) APPIMAGE_ARCH="$ARCH" ;;
        armv7l | armv7*) APPIMAGE_ARCH=armhf ;;
        *) APPIMAGE_ARCH="" ;;
    esac
    tool="${APPIMAGETOOL:-}"
    if [ -z "$APPIMAGE_ARCH" ]; then
        missing_tool "appimagetool has no build for $ARCH"
    else
        if [ -z "$tool" ]; then
            tool="$TOOLS_DIR/appimagetool-$APPIMAGE_ARCH.AppImage"
            if [ ! -x "$tool" ]; then
                mkdir -p "$TOOLS_DIR"
                echo "    downloading appimagetool ($APPIMAGE_ARCH)"
                if curl -fsSL -o "$tool.part" \
                    "https://github.com/AppImage/appimagetool/releases/download/continuous/appimagetool-$APPIMAGE_ARCH.AppImage"; then
                    mv "$tool.part" "$tool"
                    chmod +x "$tool"
                else
                    rm -f "$tool.part"
                    tool=""
                fi
            fi
        fi
        if [ -z "$tool" ]; then
            missing_tool "Cannot download appimagetool (set APPIMAGETOOL=/path/to/appimagetool)"
        else
            appdir="$STAGING_DIR/URH-NG.AppDir"
            rm -rf "$appdir"
            mkdir -p "$appdir/usr/lib"
            cp -a "$FROZEN_DIR" "$appdir/usr/lib/urh-ng"
            tr -d '\r' <data/linux/urh-ng.desktop >"$appdir/urh-ng.desktop"
            cp data/icons/appicon.png "$appdir/urh-ng.png"
            ln -s urh-ng.png "$appdir/.DirIcon"
            cat >"$appdir/AppRun" <<'APPRUN'
#!/bin/sh
# URH-NG AppImage entry point. "--cli" runs the command line interface instead of the GUI.
HERE=$(dirname "$(readlink -f "$0")")
if [ "$1" = "--cli" ]; then
    shift
    exec "$HERE/usr/lib/urh-ng/urh_cli" "$@"
fi
exec "$HERE/usr/lib/urh-ng/urh" "$@"
APPRUN
            chmod +x "$appdir/AppRun"
            out="$DIST_DIR/URH-NG-$VERSION-$APPIMAGE_ARCH.AppImage"
            # extract-and-run: works without FUSE (containers, CI)
            ARCH="$APPIMAGE_ARCH" APPIMAGE_EXTRACT_AND_RUN=1 "$tool" --no-appstream "$appdir" "$out"
            echo "    $out"
        fi
    fi
fi

if want deb; then
    stage "Debian package"
    if ! command -v dpkg-deb >/dev/null 2>&1; then
        missing_tool "dpkg-deb not found (Debian/Ubuntu: dpkg-dev, Fedora/Arch: dpkg)"
    else
        if command -v dpkg >/dev/null 2>&1; then
            DEB_ARCH=$(dpkg --print-architecture)
        else
            case "$ARCH" in
                x86_64) DEB_ARCH=amd64 ;; aarch64) DEB_ARCH=arm64 ;; armv7l) DEB_ARCH=armhf ;;
                i686) DEB_ARCH=i386 ;; *) DEB_ARCH="$ARCH" ;;
            esac
        fi
        root="$STAGING_DIR/deb"
        stage_system_tree "$root"
        glibc=$(glibc_requirement)
        mkdir -p "$root/DEBIAN"
        installed_kb=$(du -sk --exclude=DEBIAN "$root" | cut -f1)
        cat >"$root/DEBIAN/control" <<CONTROL
Package: urh-ng
Version: $VERSION
Section: hamradio
Priority: optional
Architecture: $DEB_ARCH
Installed-Size: $installed_kb
Depends: libc6 (>= ${glibc:-2.17}), libgl1, libegl1, libfontconfig1, libdbus-1-3, libxkbcommon-x11-0, libxcb-cursor0, libxcb-icccm4, libxcb-image0, libxcb-keysyms1, libxcb-randr0, libxcb-render-util0, libxcb-shape0, libxcb-xinerama0
Suggests: rtl-sdr, hackrf, airspy, bladerf, limesuite, uhd-host
Maintainer: PentHertz <contact@penthertz.com>
Homepage: https://github.com/PentHertz/urh-ng
Description: Universal Radio Hacker - Next Generation
 URH-NG is a complete suite for wireless protocol investigation with native
 support for many common Software Defined Radios, automatic protocol
 identification and an automotive RF crypto toolkit.
 .
 This package is self-contained (Python, Qt and the SDR driver libraries found
 at build time are bundled in /opt/urh-ng). Start it with urh-ng, or
 urh-ng-cli for the command line interface.
CONTROL
        out="$DIST_DIR/urh-ng_${VERSION}_${DEB_ARCH}.deb"
        if dpkg-deb --help 2>/dev/null | grep -q -- --root-owner-group; then
            dpkg-deb --root-owner-group -Zxz --build "$root" "$out"
        else
            fakeroot dpkg-deb -Zxz --build "$root" "$out"
        fi
        echo "    $out"
    fi
fi

if want rpm; then
    stage "RPM package"
    if ! command -v rpmbuild >/dev/null 2>&1; then
        missing_tool "rpmbuild not found (Debian/Ubuntu: rpm, Fedora: rpm-build)"
    else
        rpm_top="$STAGING_DIR/rpm"
        rm -rf "$rpm_top"
        mkdir -p "$rpm_top"/{BUILD,RPMS,SOURCES,SPECS,SRPMS}
        root="$STAGING_DIR/rpmroot"
        stage_system_tree "$root"
        glibc=$(glibc_requirement)
        cat >"$rpm_top/SPECS/urh-ng.spec" <<SPEC
# Binary repackaging of the PyInstaller tree: no build step, no automatic
# dependency scan (bundled libraries would be exported as Provides), no stripping.
%global debug_package %{nil}
%global __os_install_post %{nil}
%define _build_id_links none
AutoReqProv: no

Name:           urh-ng
Version:        $VERSION
Release:        1
Summary:        Universal Radio Hacker - Next Generation
License:        GPL-3.0-only
URL:            https://github.com/PentHertz/urh-ng
Requires:       glibc >= ${glibc:-2.17}
Requires:       fontconfig
Requires:       (mesa-libGL or Mesa-libGL1 or libglvnd-glx)
Requires:       (mesa-libEGL or Mesa-libEGL1 or libglvnd-egl)
Requires:       (libxkbcommon-x11 or libxkbcommon-x11-0)
Requires:       (xcb-util-cursor or libxcb-cursor0)

%description
URH-NG is a complete suite for wireless protocol investigation with native
support for many common Software Defined Radios, automatic protocol
identification and an automotive RF crypto toolkit. Self-contained build
installed in /opt/urh-ng; start it with urh-ng or urh-ng-cli.

%install
cp -a "$root"/. %{buildroot}/

%files
/opt/urh-ng
/usr/bin/urh-ng
/usr/bin/urh-ng-cli
/usr/share/applications/urh-ng.desktop
/usr/share/icons/hicolor/512x512/apps/urh-ng.png
/usr/share/icons/hicolor/scalable/apps/urh-ng.svg
%doc /usr/share/doc/urh-ng
SPEC
        rpmbuild --nodeps --define "_topdir $rpm_top" --target "$ARCH" -bb "$rpm_top/SPECS/urh-ng.spec"
        find "$rpm_top/RPMS" -name '*.rpm' -exec cp {} "$DIST_DIR/" \; -exec sh -c 'echo "    '"$DIST_DIR"'/$(basename "$1")"' _ {} \;
    fi
fi

if want wheel; then
    stage "Wheel"
    # linux_<arch> tag: for this machine and same-distro installs. PyPI wheels are
    # manylinux builds, made in Docker by data/make_manylinux_wheels.sh (see ci.yml).
    "$VENV_PY" -m pip wheel --no-deps --no-build-isolation -w "$DIST_DIR" .
fi

if want sdist; then
    stage "Source distribution"
    "$VENV_PY" -m build --sdist --no-isolation --outdir "$DIST_DIR" .
fi

stage "Done"
if [ -d "$DIST_DIR" ] && [ -n "$(ls -A "$DIST_DIR")" ]; then
    ls -lh "$DIST_DIR"
fi
if [ ${#TARGETS[@]} -eq 0 ]; then
    echo "Run from source: ./run_dev.sh"
fi
