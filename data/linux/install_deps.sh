#!/usr/bin/env bash
# Install the system packages needed to build and package URH-NG on Linux.
#
# Supported package managers: apt (Debian, Kali, Ubuntu, Mint, Raspberry Pi OS),
# dnf (Fedora, RHEL/Rocky/Alma with EPEL), pacman (Arch, Manjaro), zypper (openSUSE).
#
# Usage: data/linux/install_deps.sh [options]
#   --sdr        also install the SDR driver development packages (RTL-SDR, HackRF,
#                AirSpy, BladeRF, LimeSDR, PlutoSDR/libiio, USRP/UHD) so the native
#                backends are compiled
#   --hydrasdr   build and install the HydraSDR host library from source (/usr/local)
#   --yes, -y    do not ask for confirmation (CI, Docker)
#   --help, -h   show this help
#
# Packages that a distribution does not provide are skipped with a warning, so the
# script works across releases. Vendor SDKs (SDRplay, Harogic, Signal Hound) are not
# installed: see data/linux/BUILD_LINUX.md.
set -euo pipefail

WITH_SDR=0
WITH_HYDRASDR=0
ASSUME_YES=0

usage() {
    sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'
}

while [ $# -gt 0 ]; do
    case "$1" in
        --sdr) WITH_SDR=1 ;;
        --hydrasdr) WITH_HYDRASDR=1 ;;
        --yes | -y) ASSUME_YES=1 ;;
        --help | -h) usage; exit 0 ;;
        *) echo "Unknown option: $1" >&2; usage >&2; exit 2 ;;
    esac
    shift
done

stage() { printf '\n\033[1;36m=== %s ===\033[0m\n' "$*"; }
warn() { printf '\033[1;33m[!] %s\033[0m\n' "$*" >&2; }

if [ "$(id -u)" -eq 0 ]; then
    SUDO=()
elif command -v sudo >/dev/null 2>&1; then
    SUDO=(sudo)
else
    echo "Run this script as root or install sudo." >&2
    exit 1
fi

# Install a package list in one transaction; when that fails (a package is unknown on this
# release), retry package by package and report the ones that were skipped.
install_tolerant() {
    local installer=("$@")
    local pkgs=("${PACKAGES[@]}")
    if "${SUDO[@]}" "${installer[@]}" "${pkgs[@]}"; then
        return 0
    fi
    warn "Installing all packages at once failed, retrying one by one"
    local skipped=()
    for pkg in "${pkgs[@]}"; do
        "${SUDO[@]}" "${installer[@]}" "$pkg" || skipped+=("$pkg")
    done
    if [ ${#skipped[@]} -gt 0 ]; then
        warn "Not available on this system, skipped: ${skipped[*]}"
    fi
}

if command -v apt-get >/dev/null 2>&1; then
    PM=apt
elif command -v dnf >/dev/null 2>&1; then
    PM=dnf
elif command -v pacman >/dev/null 2>&1; then
    PM=pacman
elif command -v zypper >/dev/null 2>&1; then
    PM=zypper
else
    echo "No supported package manager found (apt, dnf, pacman, zypper)." >&2
    echo "Install by hand: a C/C++ compiler, Python 3.9+ with venv and headers, pkg-config," >&2
    echo "libusb-1.0 headers and the Qt 6 xcb runtime libraries (see BUILD_LINUX.md)." >&2
    exit 1
fi

case "$PM" in
    apt)
        # Build toolchain, Python, packaging tools (dpkg-deb, rpmbuild, AppImage checks)
        # and the runtime libraries that the PyQt6 wheel's xcb plugin loads.
        PACKAGES=(
            build-essential pkg-config git curl ca-certificates file binutils cmake
            python3 python3-venv python3-dev python3-pip
            libusb-1.0-0-dev
            dpkg-dev fakeroot rpm desktop-file-utils xvfb xauth
            libgl1 libegl1 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0
            libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-randr0
            libxcb-render-util0 libxcb-shape0 libxcb-xinerama0 libxcb-xkb1
        )
        SDR_PACKAGES=(
            librtlsdr-dev libhackrf-dev libairspy-dev libbladerf-dev
            liblimesuite-dev libiio-dev libuhd-dev
        )
        [ $WITH_SDR -eq 1 ] && PACKAGES+=("${SDR_PACKAGES[@]}")
        APT_YES=()
        [ $ASSUME_YES -eq 1 ] && APT_YES=(-y)
        stage "apt-get update"
        "${SUDO[@]}" apt-get update
        stage "Installing build dependencies (apt)"
        # env: sudo drops DEBIAN_FRONTEND from the caller's environment
        install_tolerant env DEBIAN_FRONTEND=noninteractive apt-get install "${APT_YES[@]}" --no-install-recommends
        ;;
    dnf)
        PACKAGES=(
            gcc gcc-c++ make pkgconf-pkg-config git curl file binutils cmake
            python3 python3-devel python3-pip
            libusb1-devel
            rpm-build dpkg desktop-file-utils xorg-x11-server-Xvfb
            mesa-libGL mesa-libEGL fontconfig dbus-libs libxkbcommon-x11
            xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil
        )
        SDR_PACKAGES=(
            rtl-sdr-devel hackrf-devel airspyone_host-devel bladeRF-devel
            LimeSuite-devel libiio-devel uhd-devel
        )
        [ $WITH_SDR -eq 1 ] && PACKAGES+=("${SDR_PACKAGES[@]}")
        DNF_YES=()
        [ $ASSUME_YES -eq 1 ] && DNF_YES=(-y)
        stage "Installing build dependencies (dnf)"
        install_tolerant dnf install "${DNF_YES[@]}"
        ;;
    pacman)
        # Arch packages ship their headers, there are no separate -dev packages
        PACKAGES=(
            base-devel pkgconf git curl file binutils cmake
            python python-pip
            libusb
            rpm-tools dpkg desktop-file-utils xorg-server-xvfb
            mesa fontconfig dbus libxkbcommon-x11
            xcb-util-cursor xcb-util-wm xcb-util-image xcb-util-keysyms xcb-util-renderutil
        )
        SDR_PACKAGES=(rtl-sdr hackrf airspy libbladerf limesuite libiio libuhd)
        [ $WITH_SDR -eq 1 ] && PACKAGES+=("${SDR_PACKAGES[@]}")
        PACMAN_YES=()
        [ $ASSUME_YES -eq 1 ] && PACMAN_YES=(--noconfirm)
        stage "Installing build dependencies (pacman)"
        install_tolerant pacman -S --needed "${PACMAN_YES[@]}"
        ;;
    zypper)
        PACKAGES=(
            gcc gcc-c++ make pkg-config git curl file binutils cmake
            python3 python3-devel python3-pip
            libusb-1_0-devel
            rpm-build dpkg desktop-file-utils xvfb-run
            Mesa-libGL1 Mesa-libEGL1 fontconfig libdbus-1-3 libxkbcommon-x11-0
            libxcb-cursor0 libxcb-icccm4 libxcb-image0 libxcb-keysyms1 libxcb-render-util0
        )
        SDR_PACKAGES=(
            rtl-sdr-devel hackrf-devel airspy-devel bladeRF-devel
            limesuite-devel libiio-devel uhd-devel
        )
        [ $WITH_SDR -eq 1 ] && PACKAGES+=("${SDR_PACKAGES[@]}")
        ZYPPER_YES=()
        [ $ASSUME_YES -eq 1 ] && ZYPPER_YES=(--non-interactive)
        stage "Installing build dependencies (zypper)"
        install_tolerant zypper "${ZYPPER_YES[@]}" install
        ;;
esac

if [ $WITH_HYDRASDR -eq 1 ]; then
    stage "HydraSDR host library (from source, /usr/local)"
    work=$(mktemp -d)
    trap 'rm -rf "$work"' EXIT
    git clone --depth 1 https://github.com/hydrasdr/hydrasdr-host.git "$work/hydrasdr-host"
    cmake -S "$work/hydrasdr-host" -B "$work/build" -DCMAKE_INSTALL_PREFIX=/usr/local
    cmake --build "$work/build" -j "$(nproc)"
    "${SUDO[@]}" cmake --install "$work/build"
    # The URH bindings include <hydrasdr.h> directly
    for header in hydrasdr.h hydrasdr_commands.h; do
        if [ -f "/usr/local/include/libhydrasdr/$header" ]; then
            "${SUDO[@]}" ln -sf "/usr/local/include/libhydrasdr/$header" "/usr/local/include/$header"
        fi
    done
    "${SUDO[@]}" ldconfig
fi

stage "Done"
echo "Next step: data/linux/build_linux.sh (or ./build_linux.sh from the repository root)"
