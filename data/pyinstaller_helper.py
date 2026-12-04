import os
import shutil
import sys
import time

HIDDEN_IMPORTS = [
    "packaging.specifiers",
    "packaging.requirements",
    "pkg_resources.py2_warn",
    "numpy.core._methods",
    "numpy.core._dtype_ctypes",
    "numpy.random.common",
    "numpy.random.entropy",
    "numpy.random.bounded_integers",
]
DATA = [
    ("src/urh/dev/native/lib/shared", "."),
    ("src/urh/plugins", "urh/plugins"),
]
EXCLUDE = ["matplotlib"]
# A freeze can fail on Windows while an antivirus scan or Explorer holds a file of the
# work folder (FileNotFoundError on base_library.zip): retry it before giving up
PYINSTALLER_ATTEMPTS = 3
PYINSTALLER_RETRY_DELAY_SECONDS = 5


def run_pyinstaller(cmd_list: list, env: list = None):
    cmd = " ".join(cmd_list)
    print(cmd, flush=True)

    env = [] if env is None else env
    if env:
        return os.system(" ".join(env) + " " + cmd)
    else:
        return os.system(cmd)


def run_pyinstaller_or_exit(cmd_list: list, env: list = None):
    """
    Run a PyInstaller command, retry it when it fails, and stop the build if it still fails.

    :param cmd_list: the pyinstaller command and its arguments
    :param env: environment assignments ("NAME=value") put before the command
    :return: None; exits with status 1 when every attempt failed
    """
    for attempt in range(1, PYINSTALLER_ATTEMPTS + 1):
        status = run_pyinstaller(cmd_list, env=env)
        if status == 0:
            return
        print(
            "PyInstaller failed with status {} (attempt {}/{})".format(
                status, attempt, PYINSTALLER_ATTEMPTS
            ),
            flush=True,
        )
        if attempt < PYINSTALLER_ATTEMPTS:
            time.sleep(PYINSTALLER_RETRY_DELAY_SECONDS)
    sys.exit("PyInstaller failed: " + " ".join(cmd_list))


if __name__ == "__main__":
    # UPX corrupts Qt and SDR driver DLLs; never use it even when found on PATH.
    # --noconfirm: a failed attempt leaves its output folder, which makes a retry
    # stop with "The output directory ... is not empty"
    cmd = ["pyinstaller", "--clean", "--noupx", "--noconfirm"]
    if sys.platform == "darwin":
        cmd.append("--onefile")

    for hidden_import in HIDDEN_IMPORTS:
        cmd.append("--hidden-import={}".format(hidden_import))

    urh_path = os.path.realpath(os.path.join(os.path.dirname(__file__), ".."))

    for src, dst in DATA:
        # lib/shared only exists when SDR driver libraries were fetched (Windows build):
        # PyInstaller stops with "Unable to find" on a missing --add-data source
        if not os.path.exists(os.path.join(urh_path, src)):
            print("Skipping missing data folder {}".format(src), flush=True)
            continue
        cmd.append("--add-data")
        cmd.append('"{}{}{}"'.format(src, os.pathsep, dst))

    for exclude in EXCLUDE:
        cmd.append("--exclude-module={}".format(exclude))

    if sys.platform == "darwin":
        cmd.append(
            '--icon="{}"'.format(os.path.join(urh_path, "data/icons/appicon.icns"))
        )
    else:
        cmd.append(
            '--icon="{}"'.format(os.path.join(urh_path, "data/icons/appicon.ico"))
        )

    cmd.extend(["--distpath", "./pyinstaller"])

    urh_cmd = cmd + [
        "--name=urh",
        "--windowed",
        "--workpath",
        "./urh_build",
        os.path.join(urh_path, "src/urh/main.py"),
    ]

    urh_debug_cmd = cmd + [
        "--name=urh_debug",
        "--workpath",
        "./urh_debug_build",
        os.path.join(urh_path, "src/urh/main.py"),
    ]

    cli_cmd = cmd + [
        "--workpath",
        "./urh_cli_build",
        os.path.join(urh_path, "src/urh/cli/urh_cli.py"),
    ]

    os.makedirs("./pyinstaller")
    if sys.platform == "darwin":
        run_pyinstaller_or_exit(
            urh_cmd, env=["DYLD_LIBRARY_PATH=src/urh/dev/native/lib/shared"]
        )

        import plistlib

        with open("pyinstaller/urh.app/Contents/Info.plist", "rb") as f:
            p = plistlib.load(f)
        p["NSHighResolutionCapable"] = True
        p["NSRequiresAquaSystemAppearance"] = True
        p[
            "NSMicrophoneUsageDescription"
        ] = "URH needs access to your microphone to capture signals via Soundcard."
        with open("pyinstaller/urh.app/Contents/Info.plist", "wb") as f:
            plistlib.dump(p, f)

    else:
        # urh_debug only differs from urh on Windows, where it keeps a console window
        # for the logs; elsewhere urh already logs to the terminal it is started from
        if sys.platform == "win32":
            extra_names = ("urh_cli", "urh_debug")
            commands = [urh_cmd, cli_cmd, urh_debug_cmd]
        else:
            extra_names = ("urh_cli",)
            commands = [urh_cmd, cli_cmd]
        for cmd in commands:
            run_pyinstaller_or_exit(cmd)

        # Put the extra executables next to urh so they share its libraries.
        # On Linux the executables have no extension.
        exe_suffix = ".exe" if sys.platform == "win32" else ""
        for name in extra_names:
            shutil.copy(
                "./pyinstaller/{0}/{0}{1}".format(name, exe_suffix),
                "./pyinstaller/urh/{0}{1}".format(name, exe_suffix),
            )
