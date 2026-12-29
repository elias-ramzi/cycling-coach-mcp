#!/usr/bin/env python3
"""One-command build and install for Cuisine for Mac, the web app's launcher.

    python3 scripts/build_macos.py build    # compile Cuisine.app into build/
    python3 scripts/build_macos.py install  # build + copy to ~/Applications
    python3 scripts/build_macos.py open     # install + launch
    python3 scripts/build_macos.py test     # lint plist + compile check

No Xcode project: the launcher is four Swift files, so `swiftc` builds it
directly and the .app wrapper is assembled here. Sources compile in Swift 5
mode on purpose — the server controller drives AppKit/Foundation callbacks
(Process pipes, readabilityHandler) whose closures are not Sendable, and Swift 6's
strict concurrency checking refuses that pattern outright. The controller
marshals every state change onto the main thread; the mode flag records that
this was checked rather than missed.

The app is ad-hoc signed (`codesign --sign -`): enough for Gatekeeper to accept
it on this Mac, no Apple account needed. Stdlib only; paths resolve relative to
this file.
"""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
MACOS_DIR = SCRIPTS_DIR.parent
SOURCES_DIR = MACOS_DIR / "CuisineLauncher"
BUILD_DIR = MACOS_DIR / "build"
APP_NAME = "Cuisine"
APP = BUILD_DIR / f"{APP_NAME}.app"
INSTALL_DIR = Path.home() / "Applications"
SOURCES = [
    "CuisineLauncherApp.swift",
    "ServerController.swift",
    "ContentView.swift",
    "QRCode.swift",
]


class Failure(Exception):
    """A blocker with a message already suitable for the user."""


def run(cmd: list[str], check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise Failure(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"{proc.stdout[-2000:]}{proc.stderr[-2000:]}"
        )
    return proc


def say(msg: str) -> None:
    print(msg, flush=True)


def compile_binary() -> Path:
    """swiftc the sources into a single executable."""
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    binary = BUILD_DIR / APP_NAME
    cmd = [
        "swiftc",
        "-O",
        "-swift-version",
        "5",  # see the module docstring: AppKit callbacks are not Sendable
        "-o",
        str(binary),
        *[str(SOURCES_DIR / source) for source in SOURCES],
    ]
    say("compiling " + ", ".join(SOURCES) + " …")
    run(cmd)
    return binary


def assemble_app(binary: Path) -> Path:
    """Wrap the executable in the .app structure macOS expects."""
    contents = APP / "Contents"
    macos = contents / "MacOS"
    resources = contents / "Resources"
    if APP.exists():
        shutil.rmtree(APP)
    macos.mkdir(parents=True)
    resources.mkdir(parents=True)
    shutil.copy2(binary, macos / APP_NAME)
    shutil.copy2(SOURCES_DIR / "Info.plist", contents / "Info.plist")
    icon = SOURCES_DIR / "Cuisine.icns"
    if not icon.exists():
        say("no Cuisine.icns — generating it (first build only)…")
        run([sys.executable, str(SCRIPTS_DIR / "make_icon.py")])
    shutil.copy2(icon, resources / "Cuisine.icns")
    run(["codesign", "--force", "--sign", "-", str(APP)])
    say(f"built {APP}")
    return APP


def cmd_build() -> int:
    binary = compile_binary()
    assemble_app(binary)
    say(f"run it: open {APP}")
    return 0


def cmd_install() -> int:
    cmd_build()
    INSTALL_DIR.mkdir(parents=True, exist_ok=True)
    target = INSTALL_DIR / f"{APP_NAME}.app"
    if target.exists():
        shutil.rmtree(target)
    shutil.copytree(APP, target)
    say(f"installed {target}")
    return 0


def cmd_open() -> int:
    cmd_install()
    run(["open", str(INSTALL_DIR / f"{APP_NAME}.app")])
    say("launched. Click “Ouvrir Cuisine” to start the server and the browser.")
    return 0


def cmd_test() -> int:
    say("== lint ==")
    run(["plutil", "-lint", str(SOURCES_DIR / "Info.plist")])
    say("lint ok: Info.plist")
    run([sys.executable, "-m", "py_compile", str(SCRIPTS_DIR / "build_macos.py")])
    say("py_compile ok: scripts/build_macos.py")
    run([sys.executable, "-m", "py_compile", str(SCRIPTS_DIR / "make_icon.py")])
    say("py_compile ok: scripts/make_icon.py")
    say("== compile check ==")
    compile_binary()
    say("test pass finished.")
    return 0


COMMANDS = {
    "build": cmd_build,
    "install": cmd_install,
    "open": cmd_open,
    "test": cmd_test,
}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in COMMANDS:
        say(__doc__.strip().splitlines()[0])
        say("usage: build_macos.py {" + ",".join(COMMANDS) + "}")
        return 2
    if not shutil.which("swiftc"):
        say("swiftc not found — install Xcode or the Command Line Tools.")
        return 1
    try:
        return COMMANDS[argv[1]]()
    except Failure as e:
        say(f"error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
