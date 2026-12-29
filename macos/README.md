# Cuisine for Mac — one-click launcher for the web app

A small native macOS app that starts the Cuisine web server as a child process
and opens the browser when it answers. No terminal, no copied commands.

```bash
python3 scripts/build_macos.py open     # build, install to ~/Applications, launch
```

Other commands: `build` (compile into `build/`), `install` (copy to
`~/Applications`), `test` (lint the plist + compile check).

## What it does

- **Ouvrir Cuisine** — starts the server (the project's own venv,
  `python -u -m cycling_mcp.web`, with `PYTHONPATH` pointed at the checkout's
  `src` so the code served is the code in the working tree), waits for the
  socket to answer, then opens the browser. If the server already runs, it
  just opens the browser.
- **Arrêter le serveur** — stops the child process. Quitting the app stops it
  too; closing the window quits the app, so nothing is left holding the port.
- **Partager sur le réseau local** — restarts the server with `--lan` and shows
  the token URL with a QR code (generated locally with CoreImage) to open on a
  phone. **Revenir à localhost** switches back.
- **Journal** — the server's own output, kept to the last 200 lines.
- **Réglages** — the checkout path (default `~/workspace/cycling-coach-mcp`)
  and the port (default `8765`), persisted in `UserDefaults`.

## Details worth knowing

- The server prints its URL *before* uvicorn binds. The launcher parses that
  line, then probes the socket until it answers — any HTTP status counts,
  including the LAN's 401 without a token, because a refused request still
  proves the server is listening.
- If the port is already held by another process, the URL line would look like
  success while the probe answered from the *other*, possibly stale, server.
  The launcher watches for the bind error and names the conflict instead.
- Sources compile in Swift 5 mode: the controller drives AppKit/Foundation
  callbacks (`Process` pipes, `readabilityHandler`) whose closures are not
  Sendable, which Swift 6's strict concurrency checking refuses outright. Every
  state change is marshalled onto the main thread.
- The app is ad-hoc signed (`codesign --sign -`): no Apple account needed.
  On first launch macOS may still ask for confirmation — accept it.

## Files

| File | |
|---|---|
| `CuisineLauncher/CuisineLauncherApp.swift` | entry point, menu commands, quit lifecycle |
| `CuisineLauncher/ServerController.swift` | the child process, output parsing, readiness probe |
| `CuisineLauncher/ContentView.swift` | the window |
| `CuisineLauncher/QRCode.swift` | the LAN QR code (CoreImage) |
| `CuisineLauncher/Info.plist` | the bundle definition |
| `CuisineLauncher/Cuisine.icns` | the app icon (green accent + the Sport tab's pulse) |
| `scripts/build_macos.py` | the one-command build |
| `scripts/make_icon.py` | redraws the icon (stdlib PNG writer + `sips`/`iconutil`) |

## The icon and the desktop alias

`Cuisine.icns` is committed, so builds need nothing but `swiftc`. To redraw it
(the pulse line is the `#i-sport` symbol from the web app, on the app's accent
green): `python3 scripts/make_icon.py`, then rebuild. `build_macos.py`
regenerates it automatically if it is missing.

For one-click access, put an alias on the desktop:

```bash
osascript -e 'tell application "Finder" to set d to path to desktop folder' \
          -e 'tell application "Finder" to make new alias file at d to POSIX file "/Users/elias/Applications/Cuisine.app"'
```

