#!/usr/bin/env bash
# Run URH-NG from the sources with the build venv, without packaging.
# Requires a previous build (./build_linux.sh, or data/linux/build_linux.sh --none for the
# venv and the extensions only). Arguments are forwarded to main.py, e.g. ./run_dev.sh autoclose
# Set URH_CLI=1 to run the command line interface (urh_cli.py) instead.
set -euo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"

if [ ! -x .venv/bin/python ]; then
    echo ".venv not found. Run ./build_linux.sh --none (or data/linux/build_linux.sh --none) first." >&2
    exit 1
fi

# main.py imports urh before adding src/ to sys.path
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
if [ "${URH_CLI:-0}" = "1" ]; then
    exec .venv/bin/python src/urh/cli/urh_cli.py "$@"
fi
exec .venv/bin/python src/urh/main.py "$@"
