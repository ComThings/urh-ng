#!/usr/bin/env bash
# One-command macOS build of URH-NG: installs Python and the SDR libraries with Homebrew,
# then builds pyinstaller/URH-NG.app, dist/URH-NG-<version>-macos-<arch>.dmg and a wheel.
# Options are forwarded to data/macos/build_macos.sh (see its --help), e.g.
#     ./build_macos.sh --clean --no-wheel
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
exec bash data/macos/build_macos.sh --deps "$@"
