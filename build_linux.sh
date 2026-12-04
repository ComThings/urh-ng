#!/usr/bin/env bash
# One-command Linux build of URH-NG (Debian, Kali, Ubuntu, Fedora, Arch, openSUSE).
# Installs the missing system packages (sudo), then builds the portable archive, AppImage,
# .deb, .rpm, wheel and sdist into dist/.
#
#   ./build_linux.sh                    everything, with the SDR driver -dev packages
#   ./build_linux.sh --deb --appimage   only some packages (options of data/linux/build_linux.sh)
#   ./build_linux.sh --skip-deps        do not touch system packages
#
# Own options: --skip-deps, --no-sdr (no SDR -dev packages), --hydrasdr (build the
# HydraSDR library from source), -y/--yes (no confirmation). Every other option is
# forwarded to data/linux/build_linux.sh (see data/linux/build_linux.sh --help).
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

DEPS_ARGS=()
BUILD_ARGS=()
SKIP_DEPS=0
WITH_SDR=1
for arg in "$@"; do
    case "$arg" in
        --skip-deps) SKIP_DEPS=1 ;;
        --no-sdr) WITH_SDR=0 ;;
        --hydrasdr | -y | --yes) DEPS_ARGS+=("$arg") ;;
        --help | -h) sed -n '2,/^set -euo/p' "$0" | sed '$d' | sed 's/^# \{0,1\}//'; exit 0 ;;
        *) BUILD_ARGS+=("$arg") ;;
    esac
done

[ $WITH_SDR -eq 1 ] && DEPS_ARGS+=(--sdr)

if [ $SKIP_DEPS -eq 0 ]; then
    echo "=== [1/2] System packages ==="
    bash data/linux/install_deps.sh ${DEPS_ARGS[@]+"${DEPS_ARGS[@]}"}
fi

echo "=== [2/2] Build ==="
exec bash data/linux/build_linux.sh ${BUILD_ARGS[@]+"${BUILD_ARGS[@]}"}
