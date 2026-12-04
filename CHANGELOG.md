# Changelog

All notable changes to URH-NG are documented here.

## [0.0.6]

### Added

- Linux build scripts. `./build_linux.sh` installs the system packages on
  Debian, Kali, Ubuntu, Fedora, Arch or openSUSE, then builds a portable
  `.tar.gz`, an AppImage, a `.deb`, an `.rpm`, a wheel and an sdist from one
  PyInstaller tree. `./run_dev.sh` runs URH-NG from the sources. See
  `data/linux/BUILD_LINUX.md`.
- macOS build script. `./build_macos.sh` installs the SDR libraries with
  Homebrew and builds `URH-NG.app`, a DMG and a wheel. The macOS CI job uses
  it. See `data/macos/BUILD_MACOS.md`.
- A CI workflow that builds the Linux packages on Ubuntu 22.04 for x86_64 and
  arm64, and attaches them to tagged releases.

### Changed

- `data/pyinstaller_helper.py` works on Linux. It skips missing data folders
  and builds `urh_debug` only on Windows.
- The macOS app is named `URH-NG.app`, carries the version in its
  `Info.plist`, and is built without UPX. The DMG name includes the CPU
  architecture.
- `data/Dockerfile` builds this source tree on Debian trixie with Qt 6 and
  the packaged SDR backends.
- Shell scripts, desktop entries and Dockerfiles always check out with LF line
  endings.
- Spectrum Analyzer places **Start**, **Stop**, **Clear**, and **Close** above
  **Dual SDR capture**, like Record Signal. The device log follows the last
  SDR panel and fills the remaining height.
- Record Signal device logs grow with their SDR panel. With one SDR, the log
  fills the panel. With two SDRs, each log uses the free space in its own panel.

### Fixed

- `data/manylinux.Dockerfile` is valid again: a missing line continuation
  after the HydraSDR clone broke the image build.
- Spectrum Analyzer no longer raises a `TypeError` when it is resized, or when
  **Dual SDR capture** is enabled, before the first spectrum is received.

### Chores

- Bumped version to `0.0.6`.

## [0.0.5]

### Added

- Record Signal and Spectrum Analyzer can run two native RTL-SDR receivers
  with independent device selections, tuning, and sample rates. A shared
  software start coordinates the two workers. Independent clocks can still
  cause a first-sample offset and drift.
- Record Signal shows a live waveform, capture statistics, and a dedicated
  device log for each SDR. Saving a dual capture writes two IQ files using the
  usual URH naming and adds a suffix if names collide.
- Spectrum Analyzer shows separate FFT traces, waterfalls, IQ waveforms, and
  constellation plots on a shared two-column grid. Both receivers write to
  one device log, with messages labeled by SDR.
- Interpretation can link horizontal zoom and scrolling across open signals.
  The linked views use elapsed time, so waveforms and spectrograms can follow
  one another across different sample rates.
- Interpretation can link RF parameter edits and auto-detected values across
  open signals. Undo restores each signal's previous values in one step.
- Device Identifier refresh shows a spinner while hardware is being scanned.
  In dual mode, either Refresh button animates both indicators and can fill the
  other receiver's empty selector with a different dongle.

### Changed

- Record Signal and Spectrum Analyzer place **Dual SDR capture** above the
  bordered SDR 1 settings panel and add **Close** after **Clear**.
- Record Signal keeps its capture buttons in place when dual mode is toggled.
  Single capture keeps the settings and statistics compact, and **Clear**
  empties the capture logs.
- Spectrum Analyzer places the shared device log beside **Close**.

### Fixed

- Spectrum Analyzer preserves **Y-Scale** on both FFT plots during live
  redraws. FFT bins with zero energy stay within the plot's display range.
- Interpretation accepts a drag on the Center line even when the mouse
  starts on the line before the hover cursor updates.

### Chores

- Bumped version to `0.0.5`.

## [0.0.4] - Kaiju Edition - 2026-12-01

### Added
- Kaiju plugin settings: an "Open Kaiju website" button next to "Test
  connection" opens the home page on the host of the configured API URL, to
  get an API token. It follows a custom server; the URL being edited is
  applied first.

### Changed
- Kaiju panel: the sync counter is shown in hex and decimal, as
  "0x0230 (560)" (hex padded to 4 digits for the 16-bit KeeLoq counter), in
  the result card and the Counter column of the request list. A value that is
  not an integer is still shown as received.

### Build system
- CI Windows release: the SDR libraries are fetched with `fetch_sdr_libs.ps1`
  and the release is built with `build_windows.ps1`, like a local
  `build_windows.bat` build. The released installer now includes HydraSDR
  support, and the portable zip is attached to releases. Inno Setup is
  installed with Chocolatey when ISCC is missing.
- CI macOS image renamed from `Universal.Radio.Hacker-<version>.dmg` to
  `URH-NG-<version>.dmg`.

### Chores
- Bumped version to `0.0.4`, still named "Kaiju Edition".

## [0.0.3] - Kaiju Edition - 2026-12-01

### Added
- Kaiju plugin: send the messages selected in the Interpretation or Analysis
  tab to the Kaiju rolling code analyzer (`analyze/detailed`) as bits, hex or
  pulse durations, with the frequency, symbol rate and modulation. The task is
  polled and the decoded remote (type, brand, model, serial number, sync
  counter, button, cipher) is shown in the Kaiju panel. A settings panel holds
  the API URL, the API token (with a connection test), the data format and
  the polling options. Polling can be stopped and restarted with another task
  id. Requests carry `"origin": "API URH-NG"`, so Kaiju can tell which client
  sent them.
- Kaiju panel: a "Kaiju" dock panel (bottom by default; movable, floatable,
  closable), shown or hidden with Edit > Kaiju panel. Sending messages shows
  the panel. The panel has the request list on the left (Time, Status,
  Brand / Model, Serial, Counter; the other columns can be shown with a right
  click on the header) and on the right a "Result" card, a "Raw JSON" tree
  and a "Request" tree. The card shows the remote picture, brand and model, a
  status badge, and Identity, Rolling code and Radio / Crypto groups side by
  side. Values can be selected and copied. The source, the task id and the
  "Go to messages", "Open in Kaiju" and "Poll another task id..." buttons
  are next to the picture.
- Kaiju plugin: you can send part of a message from the Interpretation tab.
  Select some bits (on one or more lines), right click and choose "Send
  selected N bits to Kaiju". Only those bits are sent; durations keep their
  exact sample positions, and the pause is sent only when the selection
  includes it. "Send N messages to Kaiju" still sends the whole messages.
- Kaiju plugin: the same works from the signal view of the Interpretation
  tab. Select part of the signal, right click and choose "Send selected N
  bits to Kaiju". The bits that start inside the selection are sent. The
  pause is sent when the selection goes past the last bit of a message.
- Kaiju plugin: the selections of every signal of the Interpretation tab are
  sent together, in the order of the signals, so messages from several files
  can be analyzed in one request.
- Kaiju panel: a "Send selected to Kaiju" button sends what is selected in
  the current tab: the selected text or signal part of the Interpretation tab
  (whole or partial messages) or the selected rows of the Analysis tab.
- Kaiju panel: an "Unselect all" button clears the selections of every
  signal of the Interpretation tab and of the Analysis tab, so no stale
  sample selection is sent by mistake.
- Kaiju panel: you can open each task's page on the Kaiju website
  (`https://<API host>/result/<task id>`). Use the "Open in Kaiju" button of
  the result card or "Open in Kaiju website" / "Copy Kaiju website link" in
  the request context menu. The link is also shown in the Raw JSON tab.
- Kaiju panel: two checkboxes keep the requests and the Analysis tab in sync.
  Their icons show the direction (Kaiju → messages, messages → Kaiju), and
  hovering explains them. "Jump to the messages": clicking a request selects
  its messages in the Analysis tab. "Jump to the decode": clicking a message
  in the Analysis tab selects the latest request sent with it. The choices
  are saved in the plugin settings.
- Kaiju plugin: the remote picture (`remoteData.imageUrl`) is downloaded in a
  background thread. Only http/https URLs and `image/*` content are
  accepted, up to 5 MB. The API token is sent only to the Kaiju API host and
  is never forwarded on a redirect. Pictures are cached in memory and on
  disk. "Clear image cache" in the plugin settings empties the cache.
- Kaiju icon, drawn in the URH-NG highlight green (#00c88c) on every theme,
  for the dock, the "Send to Kaiju" actions and the plugin list in
  Edit > Options > Plugins.
- Open, Open Folder, Save/Export, the Flipper `.sub` export and the CSV import
  remember the last folder used across restarts. Open, Open Folder and Save
  each have their own folder, so saving a capture no longer moves the Open
  dialog. A folder that no longer exists falls back to the home folder.
  Opening an archive remembers the archive's folder, not the temporary
  extraction folder.
- Capture, Spectrum Analyzer and Sniff windows restore the last used SDR
  device.
- Windows build: `build_windows.bat` installs the missing toolchain with
  winget, fetches the SDR driver libraries, compiles the extensions with MSVC
  and builds the installer (Inno Setup) and a portable zip. PyInstaller runs
  are retried and the build stops when packaging fails. See
  `data/windows/BUILD_WINDOWS.md`.
- Windows installer rebranded as URH-NG with its own AppId, publisher, URLs,
  install folder and Start menu entry. The installer is now
  `URH-NG-<version>-<arch>.exe`, like the portable zip. It no longer upgrades
  or replaces an installed upstream URH; earlier URH-NG installs must be
  uninstalled first.
- `run_dev.bat` runs URH-NG from the sources with the build venv, to test a
  change on Windows without rebuilding the installer.
- README: Windows build and run steps, Kaiju Rolling Code Analysis section.
- Plugin API: `ProtocolPlugin.get_interpretation_action()` adds plugin actions
  to the Interpretation text view and can return a list of actions.
  `TextEditProtocolView.selected_bit_ranges()` gives the bits selected on each
  line. `Plugin.set_main_window()` gives plugins the main window, for example
  to add dock widgets. `Plugin.icon_file` / `Plugin.icon` give a plugin an
  icon, which the plugin list shows.
- `ElidedLabel` takes an `elide_mode`.

### Fixed
- Plugins were always treated as enabled because `Plugin.enabled` returned a
  `Qt.CheckState`, which is always truthy in PyQt6. Disabled plugins no longer
  add menu entries or buttons.
- Network SDR: the TCP receiver wrote the payload only after the client
  closed the connection, and a payload larger than the receive buffer
  (32768 samples in spectrum mode) raised a ValueError. Raw mode now writes
  each received chunk as complete IQ samples, keeps incomplete trailing bytes
  for the next chunk, and wraps to the start of the buffer when it is full.
- Empty waveform paths with Qt 6.12: paths now start with a MoveTo element.
- Spectrum analyzer GUI freezes: slower update timer and vectorized peak
  search.
- SDR device Refresh no longer freezes the window: devices are enumerated off
  the GUI thread.
- Spectrum analyzer waterfall history is bounded, which stops the unbounded
  memory growth.
- Simulator: the simulation thread died when a trigger command was not found,
  failed, or printed non-UTF-8 output (cmd.exe uses the OEM code page). The
  output is now decoded with replacement characters and every error returns
  a return code. Ending a simulation no longer raises "cannot join current
  thread" and leaves the sniffer and sender running.
- Simulator: a receive timeout no longer crashes the simulation thread with a
  TypeError before the resend, stop or restart handling runs.

### Chores
- Bumped version to `0.0.3`, named "Kaiju Edition" (shown in About and
  `urh --version`; `src/urh/version.py` still prints the bare version for
  packaging scripts).
- Windows build: the SDR library probes write their object files to the temp
  folder instead of leaving `Users\...\Temp\urh-*\*.obj` in the repo root.
- `.gitignore`: the `lib/` patterns are anchored, so the native device sources
  are no longer ignored.

## [0.0.2] - 2026-07-10

### Build system
- Modernized packaging with a `pyproject.toml` (PEP 517) build backend, fixing
  `pip install -e .` which previously failed on the old `from src.urh...`
  imports. `setup.py` is now trimmed to just the Cython/C++ extension build and
  loads its helpers by file path so it works under build isolation.
- Kept `numpy<3.0` (URH-NG runs fine on NumPy 2.x) and kept `cython` /
  `setuptools` as runtime dependencies, since URH compiles SDR device backends
  on the fly at runtime.
- Added a `uv.lock` for reproducible development environments and modernized
  `.gitignore`.

### Fixed
- Fixed wrong int8 magnitude/demodulation on ARM/AArch64 (e.g. Raspberry Pi):
  the `iq` fused type now uses `signed char` instead of a bare `char`, whose
  signedness is platform-dependent (upstream jopohl/urh#1160). Added a
  regression test.

### Chores
- Bumped version to `0.0.2`.
- Applied `black` formatting so CI stays green.

### Credits
Thanks to the contributors whose pull requests this release builds on:

- **[@wyattearp](https://github.com/wyattearp)** — `pyproject.toml` build
  modernization and updated `.gitignore` ([#1](https://github.com/PentHertz/urh-ng/pull/1)).
- **[@pd0wm](https://github.com/pd0wm)** — `uv` integration and the isolation-safe
  build import approach ([#2](https://github.com/PentHertz/urh-ng/pull/2)).
- **[@munzzyy](https://github.com/munzzyy)** — the ARM `signed char` int8 fix and
  regression test ([#3](https://github.com/PentHertz/urh-ng/pull/3)).
