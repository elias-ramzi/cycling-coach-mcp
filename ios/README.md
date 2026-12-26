# Cuisine — iOS companion

A native SwiftUI iOS companion for the Cuisine nutrition tracker in this repo.
All data comes from **Apple Health (HealthKit)** — not from the Python backend:
the app reads what you ate and burned, and writes quick-add meals back to Health.

v1 scope: a Today screen (calories eaten, calories burned — active + basal — the
difference, the day's workouts and meals), a quick-add food flow that writes a
`dietaryEnergyConsumed` sample to HealthKit, a 7-day History tab, and a small
Settings tab. UI copy is French, matching the Cuisine web UI.

## Screens

| Tab | What it shows |
|---|---|
| **Aujourd'hui** | Three headline numbers (mangées / brûlées / différence, with the basal share and a déficit/excédent word — never color alone), the day's `HKWorkout` samples (type, duration, active energy), the day's meal entries, and a bottom-pinned **Ajouter un repas** button. Pull to refresh. |
| **Historique** | The last 7 days, most recent first: eaten, burned, difference and workout count per day. |
| **Réglages** | HealthKit authorization state with a way to the system Settings, the data source (Apple Santé or Démonstration), and the version. |

First launch on a device shows a pre-alert screen explaining what is read and
written, with a single **Continuer** button that opens the system HealthKit
permission sheet. If access is denied, the app explains what is blocked and how
to fix it (Réglages › Santé › Accès aux données et appareils › Cuisine) with a
button that opens Settings. The authorization is re-checked every time the app
returns from the background.

## Build and run

Everything goes through the Makefile in this directory — do not build with bare
`xcodebuild`: signing and version settings live in `Config/*.xcconfig` (see
below), and the project file intentionally contains none of them.

```sh
make doctor    # check the toolchain; detect the signing team and devices
make sim       # build, install and launch in the iOS simulator (mock data)
make install   # build, sign, install and launch on the paired iPhone
make update    # rebuild + reinstall on the iPhone
make test      # lint plists/JSON/scripts + simulator compile check
```

`make sim` needs no Apple account. `make install` needs the one-time manual
steps below. The app icon is regenerated with `swift scripts/make_icon.swift`
(no external tools; see *App icon* below).

### One-time manual steps

- **Sign into your Apple account once** in Xcode → Settings → Accounts.
  `make doctor` then detects your Apple Development certificate and writes your
  team ID to the gitignored `Config/Local.xcconfig`. (The team ID is read from
  the certificate's OU field, cross-checked against `security find-identity` —
  not from the CN, which is not always the team ID.)
- **Pair and trust the iPhone once** over USB (unlock it, trust this Mac,
  developer mode enabled). `make install` picks the paired iPhone from
  `xcrun devicectl list devices`; if it is paired but not connected, plug it in.

### How signing and versioning work

- `Config/Base.xcconfig` (committed) holds the defaults — bundle identifier,
  `MARKETING_VERSION` — and ends with `#include? "Local.xcconfig"`.
- `Config/Local.xcconfig` (gitignored, written by `make doctor`) holds your
  `DEVELOPMENT_TEAM`. See `Config/Local.xcconfig.example`.
- `Cuisine.xcodeproj` contains **no** `DEVELOPMENT_TEAM`,
  `PRODUCT_BUNDLE_IDENTIFIER`, `MARKETING_VERSION` or `CURRENT_PROJECT_VERSION`.
- `scripts/build_ios.py` parses the xcconfig files and passes the values as
  `xcodebuild` command-line overrides (which win over every settings tier), and
  computes `CURRENT_PROJECT_VERSION` from `git rev-list --count HEAD` — version
  bumps need no file edit. Device builds use `-sdk iphoneos`,
  `-destination platform=iOS,id=<UDID>`, `-destination-timeout 300` and
  `-allowProvisioningUpdates`; install goes through
  `xcrun devicectl device install app`.

> **Deviation from the classic xcconfig pattern:** this project uses Xcode 27's
> JSON project format (`project.xcproj`), which has no
> `baseConfigurationReference` — the build system ignores xcconfig references
> there (probed empirically). The xcconfig files are therefore consumed by
> `build_ios.py` instead of by the build system directly; the effect is the
> same (no signing secrets in the project, gitignored local overrides), and if
> Xcode ever gains xcconfig support in this format, wiring it up is a
> one-line change.

## HealthKit permissions

- `NSHealthShareUsageDescription` (read): « Cuisine lit vos calories et vos
  entraînements dans Santé pour afficher votre journée. »
- `NSHealthUpdateUsageDescription` (write): « Cuisine enregistre dans Santé les
  repas que vous ajoutez. »
- Entitlement: `com.apple.developer.healthkit` in `Cuisine.entitlements`
  (referenced by `CODE_SIGN_ENTITLEMENTS`; applied once a team signs the build —
  ad-hoc simulator signing strips it, which is harmless there).

Reads: `dietaryEnergyConsumed`, `activeEnergyBurned`, `basalEnergyBurned`,
`HKWorkoutType`. Writes: `dietaryEnergyConsumed` only — one sample per quick-add
meal, with the food name in the sample metadata under
`org.cyclingcoach.Cuisine.foodName` (samples written by other apps read back as
« Repas »). HealthKit read permission is silent — a denied read returns empty
results, which the UI shows as empty days; the gate watches the write
permission, which is observable. Nothing leaves the device: no network, no
account, no server.

## Mock data (simulator and previews)

HealthKit is not usable in the simulator, so all HealthKit access sits behind a
small protocol, `HealthDataSource` (`Cuisine/HealthDataSource.swift`):

- `HealthKitDataSource` — the real store, used on devices.
- `MockDataSource` — a deterministic week of a cyclist (French meal names,
  workouts on training days), used **unconditionally in the simulator**
  (`#if targetEnvironment(simulator)` in `CuisineApp.swift`) and in every
  `#Preview`. Foods added through quick-add are kept in memory, so the Today
  screen reacts to writes during a demo. The Settings tab says « Démonstration »
  and the Today screen carries a footer saying the data is fictive.

## App icon

`Icon/logo.svg` is the elias-ramzi.github.io logo (its `public/favicon.svg`,
color left as `currentColor`). `swift scripts/make_icon.swift` injects the
site's accent colors, rasterizes with Quick Look (`qlmanage`, built into macOS),
keys out the white surround, and composites light + dark 1024×1024 full-bleed
PNGs (radial-gradient backgrounds, `startRadius: 0` with
`.drawsBeforeStartLocation`) into the AppIcon appiconset. The in-app accent
color (`AccentColor.colorset`) uses the same pair: `#1b589e` light,
`#87c6f2` dark.

## Layout

```
ios/
├── Makefile                     # doctor, sim, install, update, test
├── Config/
│   ├── Base.xcconfig            # committed defaults + #include? "Local.xcconfig"
│   └── Local.xcconfig.example   # copy → Local.xcconfig (gitignored)
├── scripts/
│   ├── build_ios.py             # the one-command loop (stdlib only)
│   └── make_icon.swift          # app icon generation (CoreGraphics)
├── Icon/logo.svg                # logo source for the icon script
├── Cuisine.xcodeproj/           # Xcode 27 JSON project format
├── Cuisine.entitlements         # HealthKit entitlement
├── Cuisine/                     # app sources (folder-synchronized target)
│   ├── CuisineApp.swift         # entry point; picks real vs mock data source
│   ├── ContentView.swift        # permission gate ↔ tab bar routing
│   ├── AppModel.swift           # observable state; all data via the protocol
│   ├── HealthDataSource.swift   # protocol + DaySummary/FoodEntry/WorkoutEntry
│   ├── HealthKitDataSource.swift
│   ├── MockDataSource.swift
│   ├── TodayView.swift          # stats, workouts, meals, bottom action bar
│   ├── QuickAddSheet.swift      # the quick-add sheet
│   ├── HistoryView.swift
│   ├── SettingsView.swift
│   ├── PermissionGateView.swift # pre-alert + denied states
│   ├── Format.swift             # French formatters (fr_FR pinned)
│   └── Assets.xcassets/
└── .gitignore                   # Local.xcconfig, DerivedData/, xcuserdata/
```

Deployment target iOS 17, SwiftUI + HealthKit only, no dependencies.

## Design references

Built against the Apple HIG pages in the apple-design skill (read before
citing): `designing-for-ios.md › Best practices` (one-handed reach →
bottom-pinned primary action; adapt to Dark Mode and Dynamic Type),
`accessibility.md › Vision` / `› Mobility` (Dynamic Type, 44×44 pt targets,
words never color alone), `typography.md › Supporting Dynamic Type` (stats
stack at accessibility sizes), `color.md › System colors` (semantic colors,
accent reserved for primary actions), `dark-mode.md › Best practices` (no
app-specific appearance toggle), `lists-and-tables.md › Style` (grouped list),
`entering-data.md › Best practices` (choices over typing → recent-food chips;
save disabled until valid), `buttons.md › Style` (one prominent action),
`tab-bars.md › Best practices` (three single-word tabs, filled symbols),
`sheets.md › Platform considerations` (Cancel leading / Done trailing, medium
detent + grabber), `feedback.md › Best practices` (status in the interface,
empty states invite the action), `privacy.md › Requesting permission`
(pre-alert with a single Continuer button; honest purpose strings).

## v2 ideas

- Unit-test target (the Xcode 27 JSON format's test-target schema is not
  documented; add via Xcode → File → New → Target → Unit Testing Bundle, then
  `make test` picks it up automatically).
- Delete a mis-logged meal (swipe to delete the HealthKit sample).
- Editable calorie target so « différence » can be measured against a goal,
  like the web UI.
- Macros (protein/fibre) if HealthKit samples carry them.
- Widgets / Live Activities for the day's remainder.
- Localization infrastructure (copy is currently hardcoded French).
