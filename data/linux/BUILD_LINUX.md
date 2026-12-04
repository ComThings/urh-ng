# Building URH-NG on Linux

The scripts in this folder build URH-NG on Linux and package it for distribution. They work on Debian, Kali, Ubuntu
(apt), Fedora/RHEL (dnf), Arch (pacman) and openSUSE (zypper), on x86_64, arm64 and any other architecture with a
Python 3.9+ toolchain. Run them from any directory. They resolve the repository root themselves.

`.github/workflows/build_linux_packages.yml` runs the same scripts on Ubuntu 22.04 (x86_64 and arm64), so a tagged
release ships the same packages as a local build.

## One-command build

```bash
./build_linux.sh
```

It installs the missing system packages with `sudo` (build toolchain, Qt runtime libraries, SDR driver `-dev` packages),
then builds every package into `dist/`. Own options:

| Option | Effect |
|--------|--------|
| `--skip-deps` | do not install system packages |
| `--no-sdr` | do not install the SDR driver `-dev` packages |
| `--hydrasdr` | build and install the HydraSDR host library from source into `/usr/local` |
| `-y`, `--yes` | do not ask the package manager for confirmation |

Every other option is forwarded to `data/linux/build_linux.sh` (below), e.g. `./build_linux.sh --deb --appimage`.

## 1. System packages

```bash
data/linux/install_deps.sh --sdr            # add --hydrasdr for HydraSDR, -y for no prompts
```

| Group | Debian / Kali / Ubuntu packages |
|-------|-------------------------------|
| Toolchain | `build-essential pkg-config cmake git curl python3-venv python3-dev libusb-1.0-0-dev` |
| Packaging | `dpkg-dev fakeroot rpm desktop-file-utils file binutils` (+ `xvfb` for the GUI tests) |
| Qt 6 runtime (PyQt6 wheel) | `libgl1 libegl1 libfontconfig1 libdbus-1-3 libxkbcommon-x11-0 libxcb-cursor0 libxcb-icccm4 ...` |
| SDR drivers (`--sdr`) | `librtlsdr-dev libhackrf-dev libairspy-dev libbladerf-dev liblimesuite-dev libiio-dev libuhd-dev` |

The script has the equivalent lists for dnf, pacman and zypper. A package that a release does not provide is skipped
with a warning.

## 2. Build

```bash
data/linux/build_linux.sh                    # every package
data/linux/build_linux.sh --deb --appimage   # only some packages
data/linux/build_linux.sh --none             # venv + extensions only, then ./run_dev.sh
```

| Target | Output | Runs on |
|--------|--------|---------|
| `--portable` | `dist/URH-NG-<version>-linux-<arch>.tar.gz` | any distribution: unpack, run `./urh` |
| `--appimage` | `dist/URH-NG-<version>-<arch>.AppImage` | any distribution: `chmod +x`, run it (`--cli` for the CLI) |
| `--deb` | `dist/urh-ng_<version>_<debarch>.deb` | Debian, Kali, Ubuntu, Mint, Raspberry Pi OS |
| `--rpm` | `dist/urh-ng-<version>-1.<arch>.rpm` | Fedora, RHEL/Rocky/Alma, openSUSE |
| `--wheel` | `dist/urh_ng-<version>-cp3XX-cp3XX-linux_<arch>.whl` | this machine (same distribution and Python) |
| `--sdist` | `dist/urh_ng-<version>.tar.gz` | source, for `pip install` anywhere |
| `--all` | all of the above (default); a target whose tool is missing is skipped | |

| Option | Effect |
|--------|--------|
| `--clean` | delete `.venv`, compiled extensions and previous outputs first |
| `--python python3.12` | use another interpreter for the venv |
| `--system-site-packages` | use the distribution's PyQt6 (`python3-pyqt6`), for architectures without PyQt6 wheels (riscv64, armhf) |
| `--run-tests` | run `pytest tests` after compiling the extensions (under `xvfb-run` when there is no display) |
| `--strict-backends` | fail when a common native SDR backend could not be built |

The portable archive, AppImage, `.deb` and `.rpm` repackage the same PyInstaller tree (`pyinstaller/urh/`). It bundles
Python, Qt 6 and the SDR driver libraries found at build time, and the build smoke-tests it (`urh --version`, then the
GUI with `QT_QPA_PLATFORM=offscreen`). The `.deb` and `.rpm` install it in `/opt/urh-ng` with the `urh-ng` and
`urh-ng-cli` commands, a desktop entry and icons. These names do not clash with the distributions' own `urh` package.

The AppImage step downloads `appimagetool` into `build/tools`. Set `APPIMAGETOOL=/path/to/appimagetool` to use your own
copy. It runs with `APPIMAGE_EXTRACT_AND_RUN=1`, so FUSE is not needed.

### Compatibility: build on the oldest target

The bundled binaries need the glibc of the build machine or newer. The `.deb`/`.rpm` dependency on `libc6`/`glibc` is
computed from the frozen tree. A build on Kali rolling or Debian testing therefore only runs on equally recent systems.
For packages that run on most distributions, build on an older one: the CI uses Ubuntu 22.04 (glibc 2.35). Locally, a
container does the same job (Docker or Podman):

```bash
docker run --rm -v "$PWD:/ro:ro" -v "$PWD/dist-compat:/out" ubuntu:22.04 bash -c '
  cp -a /ro /src && cd /src && rm -rf .venv build dist pyinstaller &&
  data/linux/install_deps.sh --sdr -y &&
  data/linux/build_linux.sh --portable --appimage --deb --rpm &&
  cp dist/* /out/'
```

One build covers the architecture it runs on. For arm64 or other CPUs, build on such a machine (a Raspberry Pi works),
use the `ubuntu-22.04-arm` CI runner, or run the container above under QEMU with `--platform linux/arm64`.

### Wheels for PyPI

The local `--wheel` is tagged `linux_<arch>` and links the SDR libraries of this machine, so PyPI rejects it. The PyPI
wheels are `manylinux` builds made in Docker by `data/make_manylinux_wheels.sh` (see the Ubuntu job in `ci.yml`).

## Running

| From | Command |
|------|---------|
| sources (after a build) | `./run_dev.sh` (`URH_CLI=1 ./run_dev.sh --help` for the CLI) |
| portable archive | `tar xf URH-NG-*-linux-*.tar.gz && ./URH-NG-*/urh` |
| AppImage | `chmod +x URH-NG-*.AppImage && ./URH-NG-*.AppImage` |
| `.deb` | `sudo apt install ./urh-ng_*.deb`, then `urh-ng` or the **URH-NG** menu entry |
| `.rpm` | `sudo dnf install ./urh-ng-*.rpm` (openSUSE: `sudo zypper install ./urh-ng-*.rpm`), then `urh-ng` |
| Docker | see the header of `data/Dockerfile` |

To access USB SDRs as a non-root user, install the udev rules of your SDR (the distribution's `rtl-sdr`, `hackrf`,
`airspy`, ... packages ship them), or see the [URH wiki](https://github.com/jopohl/urh/wiki/SDR-udev-rules).

## SDR backends

At compile time, `src/urh/dev/native/ExtensionHelper.py` builds a native backend for each SDR whose library and header
it finds on the system. The build prints the status (`data/check_native_backends.py`). Missing backends are only a
warning unless `--strict-backends` is given.

| SDR | How to get it |
|-----|---------------|
| RTL-SDR, HackRF, AirSpy, BladeRF, LimeSDR, PlutoSDR, USRP | `install_deps.sh --sdr` (distribution packages) |
| HydraSDR | `install_deps.sh --hydrasdr` (builds [hydrasdr-host](https://github.com/hydrasdr/hydrasdr-host)) |
| SDRplay | vendor [SDRplay API](https://www.sdrplay.com/api/) (v2 `mirsdrapi-rsp`) |
| Harogic | vendor HTRA SDK: `libhtraapi.so` in the linker path and `htra_api.h` in `/usr/include` (see `build_urh_deb.yml`) |
| Signal Hound BB60 | vendor `libbb_api.so`, loaded at runtime through ctypes. It is not bundled, so install it on the target machine |

The packaged builds bundle the libraries of the backends that were compiled. Check the licence of vendor SDKs before
you redistribute a build that includes them.

## Other Linux build files

| File | Purpose |
|------|---------|
| `.github/workflows/build_urh_deb.yml` | `urh-penthertz` `.deb` for Ubuntu 24.04/26.04 (amd64, arm64, riscv64), a venv in `/opt/urh-venv` using the system PyQt6 |
| `data/make_manylinux_wheels.sh`, `data/manylinux.Dockerfile` | manylinux wheels for PyPI |
| `data/snapcraft.yaml`, `data/build_snap.sh` | snap recipe inherited from URH (core18, Qt 5); not maintained |
