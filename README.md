![URH image](https://raw.githubusercontent.com/Penthertz/urh-ng/master/data/icons/banner.png)

# URH-NG: Universal Radio Hacker - Next Generation

[![CI](https://github.com/PentHertz/urh-ng/actions/workflows/ci.yml/badge.svg)](https://github.com/PentHertz/urh-ng/actions/workflows/ci.yml)
[![Code style: black](https://img.shields.io/badge/code%20style-black-black)](https://github.com/psf/black)
[![Blackhat Arsenal 2017](https://rawgit.com/toolswatch/badges/master/arsenal/usa/2017.svg)](http://www.toolswatch.org/2017/06/the-black-hat-arsenal-usa-2017-phenomenal-line-up-announced/)
[![Blackhat Arsenal 2018](https://rawgit.com/toolswatch/badges/master/arsenal/europe/2018.svg)](http://www.toolswatch.org/2018/09/black-hat-arsenal-europe-2018-lineup-announced/)

> **Beta** -- URH-NG is currently in beta and under active testing. It will be available in the [RF Swift](https://rfswift.io) image starting with **v0.1.6**.

**URH-NG** is a next-generation fork of [Universal Radio Hacker](https://github.com/jopohl/urh), maintained by [PentHertz](https://penthertz.com). It extends URH with **automatic protocol identification against 327 protocols**, an **automotive RF crypto toolkit with 23 ciphers**, and support for **new SDR hardware** including HydraSDR, Harogic spectrum analyzers, and Signal Hound BB60.

URH-NG is a complete suite for wireless protocol investigation with native support for many common Software Defined Radios. It allows easy demodulation of signals combined with [automatic](https://dl.acm.org/doi/10.1145/3375894.3375896) detection of modulation parameters making it a breeze to identify the bits and bytes that fly over the air.
As data often gets encoded before transmission, URH-NG offers customizable decodings to crack even sophisticated encodings like CC1101 data whitening.
When it comes to protocol reverse-engineering, URH-NG is helpful in two ways. You can either manually assign protocol fields and message types or let URH-NG **automatically infer protocol fields** with a [rule-based intelligence](https://www.usenix.org/conference/woot19/presentation/pohl).
Finally, URH-NG entails a fuzzing component aimed at stateless protocols and a simulation environment for stateful attacks.

---

## What's New in URH-NG

### Auto Protocol Identification (PHZ DB)

A database of **327 protocol signatures** sourced from [rtl_433](https://github.com/merbanan/rtl_433), [Flipper-ARF](https://github.com/D4C1-Labs/Flipper-ARF), and [ProtoPirate](https://github.com/RocketGod-git/ProtoPirate). URH-NG matches captured signals against all 327 protocols using a modulation-aware scoring engine that detects encoding type (PWM, Manchester, NRZ, Miller), preamble patterns (6 types), gap structures (4 types), and field layouts (17 types).

See [SUPPORTED_PROTOCOLS.md](SUPPORTED_PROTOCOLS.md) for the full list.

### Automotive RF Crypto Toolkit (23 Ciphers)

**15 protocols auto-decode** without any user input -- just capture, demodulate, and identify:

| Protocol | Algorithm |
|----------|-----------|
| Ford V0 | XOR + bit interleave + GF(2) CRC |
| KIA V3/V4 | KeeLoq (known master key) |
| KIA V5 | 18-round mixer cipher |
| KIA V6 | AES-128 ECB |
| VAG (VW/Audi/Skoda/Seat) | AUT64 (3 key sets) + TEA |
| Somfy Telis/Keytis | Cascading XOR |
| Came Atomo | LFSR bit-flip cipher |
| Came Twee | 32-bit XOR rainbow table |
| Mazda Siemens | Parity-XOR + deinterleave |
| Phoenix V2 | 16-iter bit-shuffle |
| Security+ v1/v2 | Base-3 ternary encoding |
| Porsche Cayenne | 24-bit rotating register |
| Subaru | 24-bit serial rotation + XOR |
| Mitsubishi V0 | Counter-derived XOR |
| PSA (Peugeot/Citroen) | TEA mode 0x23 XOR |

**8 guided-decode protocols** with built-in key management and brute-force:

| Protocol | What You Provide |
|----------|-----------------|
| KeeLoq (HCS200/300, NICE, StarLine, etc.) | 64-bit manufacturer key (26 built-in keys, brute-force with 2 captures) |
| FAAC SLH | Manufacturer key + seed |
| Nice Flor-S | 32-byte rainbow table |
| Alutech AT-4N | Rainbow table (modified TEA) |
| Scher-Khan Magicar | Auto-detects PRO1 vs PRO2 |
| TEA (generic) | 128-bit key |
| AES-128 (generic) | 128-bit key |
| AUT64 (generic) | Key nibbles + S-box + P-box |

See [CRYPTO_TOOLKIT.md](CRYPTO_TOOLKIT.md) for full details.

### Dual SDR Capture

**Record Signal** and **Spectrum Analyzer** can run two native RTL-SDR receivers side by side, each with its own device, frequency, sample rate and gain. Check **Dual SDR capture** and select a different dongle for SDR 2.

- **Spectrum Analyzer:** FFT trace, waterfall, IQ waveform and constellation for each SDR, with one device log labeled by SDR
- **Record Signal:** live waveform, capture statistics and device log for each SDR. Saving writes one IQ file per SDR

A shared software start launches both receivers together. The dongles have independent clocks, so the captures can still have a small first-sample offset and drift apart over time.

![Spectrum Analyzer with two RTL-SDRs at 433.92 MHz and 868.2 MHz](data/assets/spectrum-analyzer-dual-sdr.png)

![Record Signal capturing the same remote with two RTL-SDRs](data/assets/record-signal-dual-sdr.png)

### Kaiju Rolling Code Analysis

The **Kaiju plugin** sends demodulated messages to [Kaiju](https://rolling.pandwarf.com), the rolling code analyzer of PandwaRF, and shows the decoded remote: type, brand, model, picture, serial number, sync counter, button, cipher, and more.

![Kaiju panel showing a decoded gate opener remote in the Analysis tab](data/assets/kaiju-analysis-result.png)

**Setup**

1. Enable the plugin in **Edit -> Options -> Plugins -> Kaiju** (disabled by default)
2. Paste your **API token** in the plugin settings. Get it in Kaiju: profile dropdown -> **My Profile** -> **API token**. API access depends on your Kaiju license plan
3. Click **Test connection** to check the token (no analysis quota is used)

<img src="data/assets/kaiju-plugin-settings.png" alt="Kaiju plugin settings in Edit -> Options -> Plugins" width="500">

**Usage**

- **Analysis tab:** select messages, right click -> **Send N messages to Kaiju**
- **Interpretation tab:** select bits in the text view or part of the signal, right click -> **Send selected N bits to Kaiju**. The selections of every open signal are sent together, so captures from several files can be analyzed in one request
- **Kaiju panel** (Edit -> Kaiju panel): lists the requests, with a result card, the raw JSON response, and the request sent. It can jump between a request and its messages, open the task on the Kaiju website, and poll an existing task id

**Settings:** data format (bits, hex, or pulse durations in µs), decoded or demodulated bits, one request per message or all messages as repeated codewords, optional RF parameters (frequency, symbol rate, modulation), poll interval and timeout.

> Only analyze remotes you own or are authorized to operate.

### New SDR Hardware Support

| Device | Type | Notes |
|--------|------|-------|
| **HydraSDR** | IQ stream SDR | Multi-device support, sample rate combobox |
| **Harogic** | HTRA spectrum analyzer | Multi-device support via HTRA SDK |
| **Signal Hound BB60** | Spectrum analyzer | Native integration via Signal Hound SDK |

### Enhanced Signal Processing

- **PWM encoding support** -- proper short/long pulse width demodulation
- **Miller encoding support** -- mid-bit transition detection (RFID ISO 14443, EPC Gen2)
- **FrameAnalyzer** -- detects 6 preamble types, 4 gap types, 3 encoding types automatically
- **Modulation-aware scoring** -- protocol matching considers PWM vs NRZ vs Manchester
- **Field coverage scoring** -- penalizes unlabeled trailing data for better protocol fits

### Additional Improvements

- Sample rate combobox for fixed-rate devices
- Multi-device support for HydraSDR and Harogic
- Flipper Zero SubGHz plugin
- Kaiju rolling code analysis plugin ([details](#kaiju-rolling-code-analysis))
- Dual RTL-SDR capture in Record Signal and Spectrum Analyzer ([details](#dual-sdr-capture))
- Build scripts and CI workflows for Linux (AppImage, `.deb`, `.rpm`, portable), Windows (installer, portable) and macOS (DMG)
- Contributing guide for adding protocols, crypto, and decoders ([CONTRIBUTING_DECODERS.md](CONTRIBUTING_DECODERS.md))

---

## Getting Started

- View the [installation instructions](#installation) below
- Download the [original userguide (PDF)](https://github.com/jopohl/urh/releases/download/v2.0.0/userguide.pdf) (URH basics still apply)
- Watch the [demonstration videos (YouTube)](https://www.youtube.com/watch?v=kuubkTDAxwA&index=1&list=PLlKjreY6G-1EKKBs9sucMdk8PwzcFuIPB)
- Check out the [wiki](https://github.com/jopohl/urh/wiki) for device info and SDR setup

### Quick Start: Auto Protocol Identification

1. **Capture or load** a signal in URH-NG
2. **Demodulate** the signal (auto-interpretation handles most parameters)
3. **Analyze -> Auto-identify protocol (PHZ DB)** -- matches against 327 protocols
4. If a crypto cipher is mapped, the result dialog shows **decoded fields** (SN, button, counter)
5. For user-key ciphers: **Analyze -> Crypto Toolkit** opens pre-filled with guidance

## Installation

URH-NG runs on Linux, Windows and macOS. Python 3.9+ is required to run it from source.

| Platform | Ready-made package | Build it yourself |
|----------|--------------------|-------------------|
| Linux, any distribution (x86_64, arm64) | `URH-NG-<version>-<arch>.AppImage`, `URH-NG-<version>-linux-<arch>.tar.gz` | `./build_linux.sh` |
| Debian, Kali, Ubuntu | `urh-ng_<version>_<arch>.deb` | `./build_linux.sh --deb` |
| Fedora, RHEL, openSUSE | `urh-ng-<version>-1.<arch>.rpm` | `./build_linux.sh --rpm` |
| Windows x64 | `URH-NG-<version>-x64.exe` installer, `-portable.zip` | `build_windows.bat` |
| macOS (Apple Silicon, Intel) | `URH-NG-<version>-macos-<arch>.dmg` | `./build_macos.sh` |
| Any platform with Python | `pip install urh-ng` | `pip install .` |
| Docker | | `docker build -t urh-ng -f data/Dockerfile .` |

Packages are attached to the [GitHub Releases](https://github.com/PentHertz/urh-ng/releases).

### Linux

#### Install a package

```bash
# AppImage: runs on any distribution with glibc >= 2.35 (Debian 12+, Ubuntu 22.04+, Kali, Fedora 36+, ...)
chmod +x URH-NG-*-x86_64.AppImage
./URH-NG-*-x86_64.AppImage              # add --cli for the command line interface

# Debian / Kali / Ubuntu
sudo apt install ./urh-ng_*_amd64.deb
urh-ng                                  # or the URH-NG entry of the applications menu

# Fedora / RHEL (openSUSE: sudo zypper install ./urh-ng-*.rpm)
sudo dnf install ./urh-ng-*.rpm
```

The AppImage, `.tar.gz`, `.deb` and `.rpm` are self-contained: they bundle Python, Qt 6 and the SDR driver libraries.
The `.deb`/`.rpm` install in `/opt/urh-ng` and provide the `urh-ng` and `urh-ng-cli` commands, next to the
distribution's own `urh` package if it is installed. The `urh-penthertz_*.deb` packages of the releases are built for
Ubuntu 24.04/26.04 (amd64, arm64, riscv64) and use the system PyQt6.

To access your SDR as a non-root user, install its udev rules (shipped by the distribution's `rtl-sdr`, `hackrf`, ...
packages, or see [the wiki](https://github.com/jopohl/urh/wiki/SDR-udev-rules)).

#### Build from source (Debian, Kali, Ubuntu, Fedora, Arch, openSUSE)

```bash
git clone https://github.com/PentHertz/urh-ng.git
cd urh-ng
./build_linux.sh            # system packages (sudo) + every package into dist/
./run_dev.sh                # run from the sources with the build venv
```

`./build_linux.sh` installs the build toolchain, the Qt runtime libraries and the SDR driver `-dev` packages with the
distribution's package manager. It compiles the native extensions, freezes the application with PyInstaller,
smoke-tests it, and writes these files to `dist/`:

| File | Content |
|------|---------|
| `URH-NG-<version>-linux-<arch>.tar.gz` | portable folder: unpack and run `./urh` |
| `URH-NG-<version>-<arch>.AppImage` | single-file application |
| `urh-ng_<version>_<debarch>.deb` / `urh-ng-<version>-1.<arch>.rpm` | system packages |
| `urh_ng-<version>-*.whl` / `urh_ng-<version>.tar.gz` | wheel for this machine / source distribution |

Common variants:

| Command | Effect |
|---------|--------|
| `./build_linux.sh --deb --appimage` | only these packages |
| `./build_linux.sh --skip-deps` | do not install system packages |
| `./build_linux.sh --hydrasdr` | also build the HydraSDR library from source |
| `./build_linux.sh --clean --run-tests` | full rebuild, run the test suite before packaging |
| `data/linux/build_linux.sh --none` | development setup only (venv + extensions), then `./run_dev.sh` |
| `.venv/bin/python src/urh/cythonext/build.py` | recompile only the Cython extensions after editing a `.pyx`/`.pxd` |

Packages need the glibc of the build machine or newer. A build on Kali rolling only runs on equally recent systems.
To build packages for older distributions, other architectures and container builds, see
[BUILD_LINUX.md](data/linux/BUILD_LINUX.md).

#### Run from source

To run URH-NG straight from a clone, without building any package:

```bash
git clone https://github.com/PentHertz/urh-ng.git
cd urh-ng
data/linux/install_deps.sh --sdr        # once (sudo): compiler, Python headers, Qt runtime, SDR -dev packages
data/linux/build_linux.sh --none        # creates .venv and compiles the C++ extensions, no packaging
./run_dev.sh                            # starts the GUI
```

`./run_dev.sh` runs `src/urh/main.py` with the `.venv` Python and `PYTHONPATH=src`. Arguments are passed on to URH-NG.

| Task | Command |
|------|---------|
| Command line interface | `URH_CLI=1 ./run_dev.sh --help` |
| Print the version | `./run_dev.sh --version` |
| After editing Python files | nothing to rebuild, run `./run_dev.sh` again |
| After editing a `.pyx`/`.pxd`, or installing a new SDR `-dev` package | `.venv/bin/python src/urh/cythonext/build.py`, or rerun `data/linux/build_linux.sh --none` |
| After editing a Qt Designer file in `data/ui/` | install `pyqt6-dev-tools` (provides `/usr/bin/pyuic6`). On start, `src/urh/ui/ui_*.py` is regenerated from every `.ui` file newer than it |
| Check which native SDR backends were built | `PYTHONPATH=src .venv/bin/python data/check_native_backends.py` |
| Run the tests | `.venv/bin/python -m pytest tests` (prefix with `xvfb-run -a` without a display) |
| Start over | `data/linux/build_linux.sh --clean --none` |

Without the scripts, any Python 3.9+ venv with a C++ compiler works. The extensions are compiled on the first start:

```bash
python3 -m venv .venv
.venv/bin/pip install -r data/requirements.txt
PYTHONPATH=src .venv/bin/python src/urh/main.py
```

#### With pip

```bash
sudo apt install build-essential python3-venv python3-dev librtlsdr-dev libhackrf-dev   # + other SDR -dev packages
python3 -m venv ~/.venvs/urh-ng && . ~/.venvs/urh-ng/bin/activate
pip install urh-ng          # or, from a clone: pip install .
urh-ng
```

### Windows

#### Using pip
```bash
pip install urh-ng
```

#### Building from source
The build scripts in [`data/windows`](data/windows) produce an installer and a portable zip. Both bundle native support
for HackRF, RTL-SDR, AirSpy, BladeRF, LimeSDR, PlutoSDR, USRP, SDRplay and HydraSDR.

**One click:** double-click `build_windows.bat` at the repository root. It installs the missing toolchain (Python 3.13,
VS 2022 Build Tools (C++), Inno Setup 6, Git via winget), builds the installer and the portable zip, then opens `dist`.

**From `cmd`**, run from the repository root:

```bat
git clone https://github.com/PentHertz/urh-ng.git
cd urh-ng
rem Toolchain + build in one go (options are forwarded to the build)
build_windows.bat
rem Or step by step
data\windows\install_toolchain.cmd
data\windows\build_windows.cmd
```

**From PowerShell**, call the scripts directly:

```powershell
powershell -ExecutionPolicy Bypass -File data\windows\install_toolchain.ps1
powershell -ExecutionPolicy Bypass -File data\windows\build_windows.ps1
```

Common build variants (`cmd`; the same options work with the `.ps1` scripts):

| Command | Effect |
|---------|--------|
| `data\windows\build_windows.cmd -Clean` | full rebuild: delete `.venv`, compiled extensions, SDR libs and previous outputs first |
| `data\windows\build_windows.cmd -RunTests` | also run `pytest tests` before packaging |
| `data\windows\build_windows.cmd -SkipInstaller` | portable zip only, no Inno Setup needed |
| `data\windows\build_windows.cmd -HarogicSdkDir C:\SDK\HTRA -SignalHoundSdkDir C:\SDK\SignalHound` | include the vendor SDK backends |
| `data\windows\fetch_sdr_libs.cmd -Force` | download the SDR driver libraries again |
| `.venv\Scripts\python.exe src\urh\cythonext\build.py` | recompile only the Cython extensions after editing a `.pyx`/`.pxd` |

`build_windows.bat` pauses at the end so a double-clicked window stays open; set `URH_NO_PAUSE=1` to skip the pause in
scripts. The `.cmd` and `.bat` files exit with a non-zero code when the build fails.

Outputs:
- `dist\URH-NG-<version>-x64.exe`: installer
- `dist\URH-NG-<version>-x64-portable.zip`: portable version, unzip and run `urh.exe`
- `pyinstaller\urh\`: the unpacked application (`urh.exe`, `urh_debug.exe` with a console, `urh_cli.exe`)

Harogic and Signal Hound need their vendor Windows SDKs. Pass them with `-HarogicSdkDir <dir>` and `-SignalHoundSdkDir <dir>`.
See [BUILD_WINDOWS.md](data/windows/BUILD_WINDOWS.md) for all options.

#### Running
- Installer: start **URH-NG** from the Start menu.
- Portable: run `urh.exe`. To see the logs, run `urh_debug.exe` instead.
- From the build tree, without packaging (`cmd`):
  ```bat
  set PYTHONPATH=src
  .venv\Scripts\python.exe src\urh\main.py
  ```
  PowerShell:
  ```powershell
  $env:PYTHONPATH = "src"
  .venv\Scripts\python.exe src\urh\main.py
  ```

USB SDRs need a WinUSB driver, installed for example with [Zadig](https://zadig.akeo.ie/).

If you get an error about missing `api-ms-win-crt-runtime-l1-1-0.dll`, run Windows Update or install [KB2999226](https://support.microsoft.com/en-us/help/2999226/update-for-universal-c-runtime-in-windows).

### macOS

#### Using pip
```bash
pip install urh-ng
```

#### Building from source
```bash
xcode-select --install       # once
git clone https://github.com/PentHertz/urh-ng.git
cd urh-ng
./build_macos.sh             # Homebrew SDR libraries + URH-NG.app + DMG + wheel
```

Outputs: `pyinstaller/URH-NG.app` and `dist/URH-NG-<version>-macos-<arch>.dmg`, built for the CPU of the machine
(arm64 or x86_64). The app is not signed. On first start, right click it and choose **Open**. See
[BUILD_MACOS.md](data/macos/BUILD_MACOS.md).

### Docker

```bash
docker build -t urh-ng -f data/Dockerfile .
xhost +local:docker
docker run --rm -it -e DISPLAY -v /tmp/.X11-unix:/tmp/.X11-unix \
    -v "$HOME/urh-data:/data" --device /dev/bus/usb urh-ng
```

### Running from source (all platforms)

After a build (`./build_linux.sh`, `./build_macos.sh` or `build_windows.bat`):

| Platform | Command |
|----------|---------|
| Linux | `./run_dev.sh` (`URH_CLI=1 ./run_dev.sh --help` for the CLI) |
| macOS | `PYTHONPATH=src .venv/bin/python src/urh/main.py` |
| Windows | `run_dev.bat` |

Without the build scripts, any Python 3.9+ with the packages of `data/requirements.txt` and a C++ compiler works:

```bash
git clone https://github.com/PentHertz/urh-ng.git
cd urh-ng
python3 -m pip install -r data/requirements.txt
PYTHONPATH=src python3 src/urh/main.py
```

The C++ extensions are built on first start.

## Native SDR Backends

Install the `-dev` package for your SDR **before** building or installing URH-NG for native support
(`data/linux/install_deps.sh --sdr` installs the packaged ones on Linux):

| SDR | Library | Package |
|-----|---------|---------|
| RTL-SDR | librtlsdr | `librtlsdr-dev` |
| HackRF | libhackrf | `libhackrf-dev` |
| BladeRF | libbladerf | `libbladerf-dev` |
| LimeSDR | limesuite | `liblimesuite-dev` |
| PlutoSDR | libiio | `libiio-dev` |
| USRP | uhd | `libuhd-dev` |
| AirSpy | libairspy | `libairspy-dev` |
| SDRPlay | sdrplay | SDRPlay API |
| HydraSDR | hydrasdr | [hydrasdr-host](https://github.com/hydrasdr/hydrasdr-host) |
| Harogic | HTRA SDK | Vendor SDK |
| Signal Hound BB60 | Signal Hound SDK | Vendor SDK |
| GNU Radio | gnuradio | `gnuradio-dev` |

---

## Citing URH

We encourage researchers working with URH to cite the [WOOT'18 paper](https://www.usenix.org/conference/woot18/presentation/pohl):

<details>
<summary><b>BibTeX entry</b></summary>

```bibtex
@inproceedings {220562,
author = {Johannes Pohl and Andreas Noack},
title = {Universal Radio Hacker: A Suite for Analyzing and Attacking Stateful Wireless Protocols},
booktitle = {12th {USENIX} Workshop on Offensive Technologies ({WOOT} 18)},
year = {2018},
address = {Baltimore, MD},
url = {https://www.usenix.org/conference/woot18/presentation/pohl},
publisher = {{USENIX} Association},
}
```

</details>

## Credits

URH was originally created by **Johannes Pohl** ([@jopohl](https://github.com/jopohl)).

URH-NG is maintained by **Sebastien Dudek** at [PentHertz](https://penthertz.com) ([@FlUxIuS](https://github.com/FlUxIuS)).

See [CONTRIBUTORS.md](CONTRIBUTORS.md) for the full list of contributions.

## Articles

### Hacking stuff with URH
* [Hacking Burger Pagers](https://www.rtl-sdr.com/using-a-hackrf-to-reverse-engineer-and-control-restaurant-pagers/)
* [Reverse-engineer and Clone a Remote Control](https://www.rtl-sdr.com/video-tutorial-using-universal-radio-hacker-an-rtl-sdr-and-a-microcontroller-to-clone-433-mhz-remotes/)
* [Reverse-engineering Weather Station RF Signals](https://www.rtl-sdr.com/tag/universal-radio-hacker/)
* [Reverse-engineering Wireless Blinds](https://www.rtl-sdr.com/reverse-engineering-wireless-blinds-with-an-rtl-sdr-and-controlling-them-with-amazon-alexa/)
* [Attacking Logitech Wireless Presenters (German Article)](https://www.heise.de/security/meldung/Wireless-Presenter-von-Logitech-und-Inateck-anfaellig-fuer-Angriffe-ueber-Funk-4439795.html)
* [Attacking Wireless Keyboards](https://threatpost.com/fujitsu-wireless-keyboard-unpatched-flaws/149477/)
* [Reverse-engineering a 433MHz Remote-controlled Power Socket for use with Arduino](http://www.ignorantofthings.com/2018/11/reverse-engineering-433mhz-remote.html)

### General presentations and tutorials on URH
* [Hackaday Article](https://hackaday.com/2017/02/23/universal-radio-hacker/)
* [RTL-SDR.com Article](https://www.rtl-sdr.com/reverse-engineering-signals-universal-radio-hacker-software/)
* [Short Tutorial on URH with LimeSDR Mini](https://www.crowdsupply.com/lime-micro/limesdr-mini/updates/investigating-wireless-protocols-with-universal-radio-hacker)
* [Brute-forcing a RF Device: a Step-by-step Guide](https://pandwarf.com/news/brute-forcing-a-new-device-a-step-by-step-guide/)
* [Hacking wireless sockets like a NOOB](https://olof-astrand.medium.com/hacking-wireless-sockets-like-a-noob-b57d4b4812d5)

## External Decodings
See [wiki](https://github.com/jopohl/urh/wiki/External-decodings) for community-provided decodings.

## Screenshots

### Get the data out of raw signals
![Interpretation phase](http://i.imgur.com/Wy17Zv3.png)

### Keep an overview even on complex protocols
![Analysis phase](http://i.imgur.com/ubAL3pE.png)

### Record and send signals
![Record](http://i.imgur.com/BfQpg23.png)

## License

GNU General Public License (GPL)
