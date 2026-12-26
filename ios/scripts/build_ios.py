#!/usr/bin/env python3
"""One-command build, install and update loop for the Cuisine iOS app.

    python3 scripts/build_ios.py doctor    # check the toolchain, detect team & devices
    python3 scripts/build_ios.py sim       # build, install and launch in the simulator
    python3 scripts/build_ios.py install   # build, install and launch on the paired iPhone
    python3 scripts/build_ios.py update    # alias of install (rebuild + reinstall)
    python3 scripts/build_ios.py test      # lint plists/scripts + compile check (+ tests if any)

Signing and version settings live in Config/Base.xcconfig and the gitignored
Config/Local.xcconfig — never in the project file. The Xcode 27 JSON project
format (project.xcproj) has no baseConfigurationReference (probed: the build
system ignores xcconfig keys there), so this script parses the xcconfig files
itself and passes the values as xcodebuild command-line overrides, which win
over every other settings tier. CURRENT_PROJECT_VERSION comes from
`git rev-list --count HEAD` so version bumps need no file edit.

Stdlib only. Run from anywhere; paths resolve relative to this file.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
IOS_DIR = SCRIPTS_DIR.parent
REPO_ROOT = IOS_DIR.parent  # the git checkout containing ios/
PROJECT = IOS_DIR / "Cuisine.xcodeproj"
SCHEME = "Cuisine"
APP_NAME = "Cuisine"
BASE_XCCONFIG = IOS_DIR / "Config" / "Base.xcconfig"
LOCAL_XCCONFIG = IOS_DIR / "Config" / "Local.xcconfig"
DERIVED_DATA = IOS_DIR / "DerivedData"
DEFAULT_BUNDLE_ID = "org.cyclingcoach.Cuisine"


class Failure(Exception):
    """A blocker with a message already suitable for the user."""


def run(cmd: list[str], cwd: Path | None = None, check: bool = True) -> subprocess.CompletedProcess:
    proc = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True)
    if check and proc.returncode != 0:
        raise Failure(
            f"command failed ({proc.returncode}): {' '.join(cmd)}\n"
            f"{proc.stdout[-2000:]}{proc.stderr[-2000:]}"
        )
    return proc


def say(msg: str) -> None:
    print(msg, flush=True)


# ---------------------------------------------------------------------------
# xcconfig parsing (subset: assignments, // comments, #include / #include?)
# ---------------------------------------------------------------------------


def parse_xcconfig(path: Path, _seen: set[Path] | None = None) -> dict[str, str]:
    """Parse an .xcconfig file, following includes. Later assignments win."""
    _seen = _seen or set()
    path = path.resolve()
    if path in _seen:
        return {}
    _seen.add(path)
    if not path.exists():
        return {}
    settings: dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("//"):
            continue
        include = re.match(r'#include\??\s+"([^"]+)"', line)
        if include:
            settings.update(parse_xcconfig(path.parent / include.group(1), _seen))
            continue
        assignment = re.match(r"([A-Za-z_][A-Za-z0-9_]*(?:\[[^\]]*\])?)\s*=\s*(.*)$", line)
        if assignment:
            key, value = assignment.group(1), assignment.group(2)
            value = re.sub(r"\s*//.*$", "", value).strip()  # trailing comment
            settings[key] = value
    return settings


def load_settings() -> dict[str, str]:
    """Base.xcconfig with its #include? "Local.xcconfig" already merged."""
    return parse_xcconfig(BASE_XCCONFIG)


# ---------------------------------------------------------------------------
# Team detection: certificate OU, cross-checked against valid identities
# ---------------------------------------------------------------------------


def detect_team() -> tuple[str | None, str | None]:
    """Return (team_id, identity_name) from the Apple Development certificate.

    The team ID is the certificate's OU field — NOT the 10-character id in
    the common name, which is not always the team id. The certificate's SHA-1
    fingerprint must match a valid code-signing identity, so expired or
    untrusted certificates are ignored.
    """
    ident_out = run(["security", "find-identity", "-v", "-p", "codesigning"], check=False).stdout
    identities: dict[str, str] = {}
    for line in ident_out.splitlines():
        m = re.match(r'\s*\d+\)\s+([0-9A-Fa-f]{40})\s+"(.*)"', line)
        if m:
            identities[m.group(1).upper()] = m.group(2)

    pem = run(
        ["security", "find-certificate", "-a", "-c", "Apple Development", "-p"], check=False
    ).stdout
    blocks = re.findall(r"-----BEGIN CERTIFICATE-----.*?-----END CERTIFICATE-----", pem, re.S)
    for block in blocks:
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", suffix=".pem", delete=False) as f:
            f.write(block)
            pem_path = f.name
        try:
            out = run(
                ["openssl", "x509", "-in", pem_path, "-noout", "-fingerprint", "-sha1", "-subject"],
                check=False,
            ).stdout
        finally:
            os.unlink(pem_path)
        fp = re.search(r"[Ss][Hh][Aa]1 [Ff]ingerprint=([0-9A-Fa-f:]+)", out)
        subj = re.search(r"subject=\s*(.*)", out)
        if not fp or not subj:
            continue
        sha = fp.group(1).replace(":", "").upper()
        if sha not in identities:
            continue
        ou = re.search(r"OU=([A-Za-z0-9]+)", subj.group(1))
        if ou:
            return ou.group(1), identities[sha]
    return None, None


def write_local_xcconfig(team: str) -> None:
    """Write (or update) the gitignored Local.xcconfig with the detected team."""
    header = (
        "// Local overrides — GITIGNORED, never commit this file.\n"
        "// Written by scripts/build_ios.py doctor; edit by hand if you like.\n"
    )
    lines = [header]
    if LOCAL_XCCONFIG.exists():
        kept = [
            line
            for line in LOCAL_XCCONFIG.read_text(encoding="utf-8").splitlines()
            if line.strip()
            and not line.strip().startswith("//")
            and not line.strip().startswith("DEVELOPMENT_TEAM")
        ]
        lines.extend(kept)
    lines.append(f"DEVELOPMENT_TEAM = {team}")
    LOCAL_XCCONFIG.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ---------------------------------------------------------------------------
# Device & simulator discovery
# ---------------------------------------------------------------------------


def list_devices() -> list[dict]:
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        out_path = f.name
    try:
        run(["xcrun", "devicectl", "list", "devices", "--json-output", out_path])
        data = json.loads(Path(out_path).read_text(encoding="utf-8"))
    finally:
        os.unlink(out_path)
    return data.get("result", {}).get("devices", [])


def device_udid(device: dict) -> str:
    """The classic UDID xcodebuild -destination expects. devicectl also
    accepts the top-level UUID-style identifier, but the UDID works for both."""
    udid = device.get("hardwareProperties", {}).get("udid")
    if udid:
        return udid
    ident = device.get("identifier", "")
    if isinstance(ident, dict):
        return ident.get("identifier", "")
    return ident


def pick_device() -> tuple[str, str]:
    """Return (udid, name) of the paired physical iPhone, connected preferred."""
    paired = []
    for dev in list_devices():
        hardware = dev.get("hardwareProperties", {})
        connection = dev.get("connectionProperties", {})
        if hardware.get("reality") != "physical":
            continue
        if hardware.get("productFamily") != "iPhone":
            continue
        if connection.get("pairingState") != "paired":
            continue
        paired.append(dev)
    if not paired:
        raise Failure(
            "no paired iPhone found.\n"
            "One-time manual step: plug the iPhone in over USB, unlock it and\n"
            "trust this Mac, then re-run. (Developer mode must be enabled on it.)"
        )
    connected = [
        d for d in paired if d.get("connectionProperties", {}).get("tunnelState") == "connected"
    ]
    chosen = (connected or paired)[0]
    name = chosen.get("deviceProperties", {}).get("name", "iPhone")
    if not connected:
        say(f"note: {name} is paired but not connected right now — plug it in and unlock it.")
    return device_udid(chosen), name


def pick_simulator() -> tuple[str, str]:
    out = run(["xcrun", "simctl", "list", "devices", "available", "-j"]).stdout
    data = json.loads(out)
    candidates = []
    for _runtime, devices in data.get("devices", {}).items():
        for dev in devices:
            if dev.get("isAvailable", True) and "iPhone" in dev.get("name", ""):
                candidates.append((dev["name"], dev["udid"]))
    if not candidates:
        raise Failure("no available iPhone simulator found (xcrun simctl list devices).")
    for name, udid in candidates:
        if name == "iPhone 17":
            return udid, name
    name, udid = candidates[0]
    return udid, name


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------


def git_commit_count() -> str:
    proc = run(["git", "rev-list", "--count", "HEAD"], cwd=REPO_ROOT, check=False)
    if proc.returncode != 0:
        say("warning: not a git checkout — build number defaults to 1")
        return "1"
    return proc.stdout.strip()


def build(simulator: bool) -> tuple[Path, dict[str, str]]:
    settings = load_settings()
    bundle_id = settings.get("PRODUCT_BUNDLE_IDENTIFIER", DEFAULT_BUNDLE_ID)
    marketing = settings.get("MARKETING_VERSION", "1.0")
    team = settings.get("DEVELOPMENT_TEAM", "").strip()

    overrides = [
        f"PRODUCT_BUNDLE_IDENTIFIER={bundle_id}",
        f"MARKETING_VERSION={marketing}",
        f"CURRENT_PROJECT_VERSION={git_commit_count()}",
    ]
    if team:
        overrides.append(f"DEVELOPMENT_TEAM={team}")

    configuration = "Debug" if simulator else "Release"
    cmd = [
        "xcodebuild",
        "-project",
        PROJECT.name,
        "-scheme",
        SCHEME,
        "-configuration",
        configuration,
        "-derivedDataPath",
        str(DERIVED_DATA),
    ]
    if simulator:
        udid, name = pick_simulator()
        say(f"building for simulator {name}…")
        cmd += ["-destination", f"platform=iOS Simulator,id={udid}"]
    else:
        if not team:
            raise Failure(
                "no DEVELOPMENT_TEAM — device builds need signing.\n"
                "One-time manual step: sign into your Apple account in\n"
                "Xcode → Settings → Accounts, then re-run `make doctor`."
            )
        udid, name = pick_device()
        say(f"building for device {name} ({udid})…")
        cmd += [
            "-sdk",
            "iphoneos",
            "-destination",
            f"platform=iOS,id={udid}",
            "-destination-timeout",
            "300",  # first build can prepare the device
            "-allowProvisioningUpdates",
        ]
    cmd += ["build", *overrides]
    say(" ".join(cmd[:8]) + " …")
    run(cmd, cwd=IOS_DIR)

    platform = "iphonesimulator" if simulator else "iphoneos"
    app = DERIVED_DATA / "Build" / "Products" / f"{configuration}-{platform}" / f"{APP_NAME}.app"
    if not app.exists():
        raise Failure(f"build finished but {app} was not produced.")
    say(f"built {app}")
    return app, settings


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------


def cmd_doctor() -> int:
    ok = True
    say("== Cuisine iOS doctor ==")

    version = run(["xcodebuild", "-version"], check=False).stdout.splitlines()
    say(f"xcodebuild: {version[0] if version else 'MISSING'}")
    if not version:
        ok = False
    say(f"python: {sys.version.split()[0]} (need 3.10+)")

    say(f"project: {'ok' if PROJECT.exists() else 'MISSING'} ({PROJECT.name})")
    ok = ok and PROJECT.exists()

    team, identity = detect_team()
    if team:
        write_local_xcconfig(team)
        say(f"team: {team} ({identity}) → written to Config/Local.xcconfig (gitignored)")
    else:
        say("team: NOT FOUND. One-time manual step: sign into your Apple account in")
        say("  Xcode → Settings → Accounts (a paid membership avoids 7-day re-signing),")
        say("  then re-run `make doctor`. Simulator builds still work without it.")

    try:
        udid, name = pick_simulator()
        say(f"simulator: {name} ({udid})")
    except Failure as e:
        say(f"simulator: {e}")
        ok = False

    try:
        udid, name = pick_device()
        say(f"device: {name} ({udid})")
    except Failure as e:
        say(f"device: {e}")

    say(
        f"version: MARKETING_VERSION from Base.xcconfig, build = git commit count"
        f" ({git_commit_count()})"
    )
    say("")
    say("ready." if ok else "some checks failed — see above.")
    return 0 if ok else 1


def cmd_sim() -> int:
    app, settings = build(simulator=True)
    bundle_id = settings.get("PRODUCT_BUNDLE_IDENTIFIER", DEFAULT_BUNDLE_ID)
    udid, name = pick_simulator()
    run(["xcrun", "simctl", "boot", udid], check=False)
    run(["xcrun", "simctl", "bootstatus", udid, "-b"])
    run(["xcrun", "simctl", "install", udid, str(app)])
    out = run(["xcrun", "simctl", "launch", udid, bundle_id]).stdout.strip()
    say(f"launched on {name}: {out}")
    say("the simulator runs the mock data source (HealthKit is not usable there).")
    subprocess.Popen(["open", "-a", "Simulator"])
    return 0


def cmd_install() -> int:
    app, settings = build(simulator=False)
    bundle_id = settings.get("PRODUCT_BUNDLE_IDENTIFIER", DEFAULT_BUNDLE_ID)
    udid, name = pick_device()
    say(f"installing on {name}…")
    run(["xcrun", "devicectl", "device", "install", "app", "--device", udid, str(app)])
    say(f"installed. launching {bundle_id}…")
    run(
        ["xcrun", "devicectl", "device", "process", "launch", "--device", udid, bundle_id],
        check=False,
    )
    say("done. On first launch, tap Continuer to grant HealthKit access.")
    return 0


def cmd_test() -> int:
    say("== lint ==")
    # plutil on this macOS does not parse JSON (it reads it as an OpenStep
    # plist), so JSON files go through python's json.tool instead.
    targets = [IOS_DIR / "Cuisine.entitlements"]
    targets += sorted(IOS_DIR.glob("Cuisine/Assets.xcassets/**/Contents.json"))
    for path in targets:
        if path.suffix == ".json":
            proc = subprocess.run(
                [sys.executable, "-m", "json.tool", str(path)], capture_output=True, text=True
            )
            if proc.returncode != 0:
                raise Failure(f"invalid JSON: {path}\n{proc.stderr}")
        else:
            run(["plutil", "-lint", str(path)])
        say(f"lint ok: {path.relative_to(IOS_DIR)}")
    run([sys.executable, "-m", "py_compile", str(SCRIPTS_DIR / "build_ios.py")])
    say("py_compile ok: scripts/build_ios.py")

    say("== compile check (simulator build) ==")
    build(simulator=True)

    listing = run(["xcodebuild", "-project", PROJECT.name, "-list"], cwd=IOS_DIR).stdout
    if re.search(r"^\s+\S*Tests\s*$", listing, re.M):
        say("== unit tests ==")
        settings = load_settings()
        udid, _ = pick_simulator()
        run(
            [
                "xcodebuild",
                "-project",
                PROJECT.name,
                "-scheme",
                SCHEME,
                "-destination",
                f"platform=iOS Simulator,id={udid}",
                "-derivedDataPath",
                str(DERIVED_DATA),
                f"PRODUCT_BUNDLE_IDENTIFIER={settings.get('PRODUCT_BUNDLE_IDENTIFIER', DEFAULT_BUNDLE_ID)}",
                "test",
            ],
            cwd=IOS_DIR,
        )
    else:
        say("no unit-test target in the project yet — compile check only.")
        say("(add one via Xcode: File → New → Target → Unit Testing Bundle)")
    say("test pass finished.")
    return 0


COMMANDS = {
    "doctor": cmd_doctor,
    "sim": cmd_sim,
    "install": cmd_install,
    "update": cmd_install,  # no bridge to restart: rebuild + reinstall is the update
    "test": cmd_test,
}


def main(argv: list[str]) -> int:
    if len(argv) != 2 or argv[1] not in COMMANDS:
        say(__doc__.strip().splitlines()[0])
        say("usage: build_ios.py {" + ",".join(COMMANDS) + "}")
        return 2
    if not shutil.which("xcodebuild"):
        say("xcodebuild not found — is Xcode installed and xcode-select set?")
        return 1
    try:
        return COMMANDS[argv[1]]()
    except Failure as e:
        say(f"error: {e}")
        return 1


if __name__ == "__main__":
    sys.exit(main(sys.argv))
