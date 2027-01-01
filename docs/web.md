# Cuisine — the nutrition web UI

A browser front end for [the nutrition layer](nutrition.md): the daily loop from a nutrition chat,
with screens for the parts that are quicker to tap than to type. It reads and writes the same
database as the MCP server, through the same functions.

```bash
pip install "cycling-coach-mcp[web]"
cycling-coach-web              # http://127.0.0.1:8765, this machine only
cycling-coach-web --lan        # the home network too, behind a token (URL + QR code printed)
```

## What it does

| View | |
|---|---|
| **Sport** (first tab, and the view the app opens on) | A **window selector** — presets (7 / 30 / 90 days, 1 year) or custom start/end dates, remembered across reloads — drives everything below: form (CTL/ATL/TSB) with its trend chart over the window, the objective, **statistics per sport family** over the window (sessions, distance, duration, elevation, load — totals computed server-side, missing measurements counted rather than folded to zero), the daily load chart, and the activity log over the window, filterable by sport family. |
| **Journal** — **Jour** side | What is left today (kcal, protein, fibre) and the four meals, with the remaining kcal as the one hero number ("155 mangées · objectif 2 200 kcal"). Each meal card ends with a full-width **Ajouter** button (thumb zone on a phone) that opens the add panel already set to that meal; the meal in progress also offers **Ajout rapide** chips — your recent foods at the amount you last ate, plus the saved meal you keep for an empty slot — each logging in one tap with *Annuler*. Tap an entry to change or delete it, or a logged meal's name to move or delete it whole. |
| **Journal** — **Semaine** side (same tab, **Jour / Semaine** switch at the top) | The week judged on its average: each macro as value / target with the signed difference per day, empty days excluded and said so ("Sur les 5 jours notés — 2 jours vides exclus"), a seven-column chart of each day's calories against **its own** target line, and the weight trend (7-day mean against the goal rate) with a sparkline. The switch is a pair of real links, so `#/aujourdhui` and `#/semaine` both still deep-link into the tab. |
| **Aliments** | The food base and saved meals behind **one search** over both: browsing groups by letter, searching keeps relevance order, Enter opens the top match, a miss offers **Créer « … »** prefilled. Add, edit, delete; a food that a logged day or a saved meal uses cannot be deleted, and the refusal names it. |
| **Coach** | A chat from every screen (the button sits in each view's header): "what can I eat tonight?", "I had a croissant", "plan my dinner" — or one tap on a suggestion chip. Thinking dots, tool-activity chips and a streaming caret show progress; a failed exchange offers **Réessayer** (withheld when a write already succeeded, so nothing logs twice). It follows the [nutrition skill](../.agents/skills/nutrition/SKILL.md) and the [coaching skill](../.agents/skills/coaching/SKILL.md) and calls the tools itself, so what it logs shows up on the page. |

**The add panel** lists saved meals, the foods you log most (with the amount you last ate) and the
rest of the base, with one search over all of it. Picking something puts it on the plate, where you
adjust the grams and see what would remain; nothing is logged until the button at the bottom. The
plate footer leads with the decision — **"Il restera X kcal…"** — and the log button is full-width
above the safe area. So previewing a dinner and logging one are the same gesture. Food outside the
base goes in as a free estimate (marked ≈, never priced) or becomes a new food on the spot. Several
foods together can be kept as a saved meal. From the keyboard: type, Enter to take the first result,
the grams, Enter, then Enter on the empty search to log; ArrowDown walks from the search into the
results and back.

**Targets hold until you change them.** A day with none of its own is read against the last ones
confirmed before it, and the card says which day they date from. A target set for a training day, a
big session or a race carries only to days of the same type, never to the rest day after it. On a
big session, a race or a race eve, the page says that the usual targets do not count the effort and
offers to adapt them. The rule lives in `nutrition.day_summary`, so the coach, the week and the MCP
server read the same targets.

**Every log can be undone.** The toast after a log says which meal it went to and carries
*Annuler*; Ctrl+Z (⌘Z) does the same outside a text field. It deletes exactly the entries that log
created, by id, so nothing logged before or since is touched. One level, for ten minutes.

**Every number comes from the server.** The page never adds food up. A plate is previewed by
`estimate_items`, which goes through the same code as `log_food`, so the preview and the logged
entry cannot disagree.

## The coach chat

The chat runs on **your Claude Code login**, through the Claude Agent SDK. There is no API key. If
the chat answers that Claude Code is not connected, run `claude auth login` in a terminal once.

It drives this package's own MCP server, started as a subprocess, with:

- **only this server's nutrition tools**, each named explicitly. Reads: `day_summary`,
  `estimate_meal`, `search_ingredients`, `list_meals`, `get_profile`, `get_goal`, `week_summary`,
  `suggest_targets`, `get_week`. Writes: `log_food`, `log_meal`, `edit_log_entry`,
  `delete_log_entry`, `add_ingredients`, `update_ingredient`, `save_meal`, `confirm_targets`,
  `log_weight`.
- **no built-in tools at all**: no shell, no files, no web.
- **none of your own Claude settings**: no `CLAUDE.md`, plugins or permission rules.

**Garmin, read-only, when it is installed.** If the Garmin MCP server is found — at
`~/garmin_mcp/.venv/bin/garmin-mcp`, or wherever `CYCLING_COACH_GARMIN_MCP` points — the chat
starts it as a second subprocess and may also call `get_activities`, `get_activities_by_date`,
`get_activities_fordate` and `get_activity`, plus this server's `import_activities` and
`list_activities`. That is the whole loop: "import my rides from this week" reads them from Garmin
and hands the payload to `import_activities` **unchanged** — the import reads the fork's curated
field names where they are, so no digit is retyped between the two tools. No Garmin write tool is
ever offered: uploading and deleting stay in the skills, in front of a human. Without the server
the chat is exactly the nutrition chat above.

Deleting a food or a meal, and exporting or restoring the database, are left to the UI or a full
Claude session. A conversation lasts for the day and is resumed from the browser's storage.

## Security

- **Localhost by default.** Bound to `127.0.0.1`, with no token: anyone who can reach that address
  can already read the database file.
  - Only `localhost`/`127.0.0.1` `Host` headers are accepted, which blocks DNS rebinding.
  - Every write needs an `X-Cuisine` header, which a page on another site cannot send without a
    preflight this app never answers.
- **`--lan` requires a token.** The token is random, stored next to the database as `web-token`
  (mode 600) and printed with the URL.
  - The first visit with `?t=` trades it for an HttpOnly, SameSite=Strict cookie, and the token is
    removed from the address bar.
  - Every path needs that cookie.
- **The page cannot choose the athlete.** `athlete_id` is refused, and `import_data`/`export_data`
  are not exposed.
- **Strict CSP**: no inline script or style. Chat replies are rendered from a small markdown subset
  into text nodes, never through `innerHTML`.

## HTTPS and installing it on a phone

A service worker, and so installing the app and opening it offline, needs a secure context: HTTPS,
or localhost. Over plain HTTP on the LAN the app works fully, except that it can't be installed.
For HTTPS, pass a certificate:

```bash
cycling-coach-web --lan --cert cert.pem --key key.pem   # e.g. from mkcert or `tailscale cert`
```

The service worker caches the app shell only, never data. Offline, the app shows that it is
offline rather than yesterday's numbers.

## Frontend

There is no build step: ES modules and one stylesheet in `src/cycling_mcp/web/static/`, shipped in
the wheel. It follows Chrome's [modern-web-guidance](https://github.com/GoogleChrome/modern-web-guidance),
and the support target is Baseline "newly available", with these fallbacks:
- **Native `<dialog>`** with `closedby="any"`. Where `closedby` is missing (Safari), a script adds
  light dismiss.
- **Invoker commands** (`command`/`commandfor`) open and close dialogs. Where they are missing, a
  click handler does the same; there is no CDN polyfill, which the CSP would block anyway.
- **View Transitions** between views, skipped under `prefers-reduced-motion`. Focus moves to the
  new view's heading.
- **Forms** use `:user-invalid`, with errors linked through `aria-describedby` and announced in one
  live region.
- **Theming** uses `color-scheme` and `light-dark()` tokens, `@layer` cascade layers, container
  queries and logical properties.

## Deploying it later

Today it runs on your machine. To serve it at `nutrition.elias-ramzi.fr`, you need a host that runs
Python, such as a small VPS. The shared hosting behind `elias-ramzi.fr` serves PHP and static files
only, and can't proxy a path to another machine. These are already in place for that move:
- **`--root-path`** for serving behind a reverse proxy. Every URL in the page is relative.
- **One auth hook**, `web/auth.py`. A GitHub sign-in backend replaces the LAN token there.
- **`CYCLING_COACH_DB`** sets the database path, and **`CLAUDE_CODE_OAUTH_TOKEN`** (from
  `claude setup-token`) lets the chat run without an interactive login.

**Still to decide:** where the database lives. Once it is on the server, the MCP server Claude uses
must point at that copy, for example by serving the MCP server remotely. Otherwise there are two
food logs.
