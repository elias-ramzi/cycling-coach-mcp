// Sport: the training log across every sport, over a window the athlete
// chooses. The dashboard leads — form (CTL/ATL/TSB) with its trend over the
// window, the objective it is built toward, the window's statistics per sport
// family, and the daily load chart — with the imported activities below,
// filterable by sport family. Every figure comes from the coach layer's own
// arithmetic; this view never adds up a number the server could have computed.
import { addDays, api, dateLabel, el, num0, num1, todayIso } from "../ui.js";

// The view's own stylesheet, injected once — same pattern as week.js, because
// index.html and app.css are not ours to edit.
function injectStyles() {
  if (document.getElementById("sport-style")) return;
  const link = document.createElement("link");
  link.id = "sport-style";
  link.rel = "stylesheet";
  link.href = "js/views/sport.css";
  document.head.appendChild(link);
}
injectStyles();

const SPORT_LABELS = {
  cycling: "Vélo",
  running: "Course",
  swimming: "Nage",
  skiing: "Ski de rando",
  other: "Autre",
  unknown: "Sans type",
};
const sportLabel = (sport) => SPORT_LABELS[sport] ?? "?";

/** The sport filter, kept across refreshes; null means every family. */
let sportFilter = null;

// ---- the window ------------------------------------------------------------

const WINDOW_KEY = "cuisine.sport.window.v1";
const PRESETS = [
  { id: "7", days: 7, label: "7 j", range: "7 derniers jours" },
  { id: "30", days: 30, label: "30 j", range: "30 derniers jours" },
  { id: "90", days: 90, label: "90 j", range: "90 derniers jours" },
  { id: "365", days: 365, label: "1 an", range: "12 derniers mois" },
];

/** The chosen window, kept across refreshes and reloads; default 30 days. */
let sportWindow = loadWindow();

const isIsoDate = (text) =>
  typeof text === "string" && /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(text));

function loadWindow() {
  try {
    const saved = JSON.parse(localStorage.getItem(WINDOW_KEY) ?? "null");
    if (saved && PRESETS.some((preset) => preset.id === saved.preset)) return { preset: saved.preset };
    if (saved?.preset === "custom" && isIsoDate(saved.start) && isIsoDate(saved.end)) return saved;
  } catch {
    // Storage unavailable or corrupt: the default window below applies.
  }
  return { preset: "30" };
}

function saveWindow() {
  try {
    localStorage.setItem(WINDOW_KEY, JSON.stringify(sportWindow));
  } catch {
    // Private mode: the window simply does not survive the reload.
  }
}

function windowRange(today) {
  if (sportWindow.preset === "custom") {
    return {
      start: sportWindow.start,
      end: sportWindow.end,
      label: `du ${dateLabel(sportWindow.start)} au ${dateLabel(sportWindow.end)}`,
    };
  }
  const preset = PRESETS.find((p) => p.id === sportWindow.preset) ?? PRESETS[1];
  return { start: addDays(today, -(preset.days - 1)), end: today, label: preset.range };
}

/** "1 h 30", "50 min", "45 s" — a duration a phone reads at a glance. */
function formatDuration(seconds) {
  if (seconds == null || seconds <= 0) return "?";
  const total = Math.round(seconds);
  const h = Math.floor(total / 3600);
  const m = Math.round((total - h * 3600) / 60);
  if (h && m) return `${h} h ${String(m).padStart(2, "0")}`;
  if (h) return `${h} h`;
  if (m) return `${m} min`;
  return `${total} s`;
}

/** "10,2 km" — one decimal, because a 10k and a 10.4k are different runs. */
const formatDistance = (meters) =>
  meters == null || meters <= 0 ? null : `${num1(meters / 1000)} km`;

/** "5:12/km" from duration and distance; null when either is missing. */
function formatPace(durationS, distanceM) {
  if (!durationS || !distanceM || distanceM <= 0) return null;
  const perKm = durationS / (distanceM / 1000);
  const m = Math.floor(perKm / 60);
  const s = Math.round(perKm - m * 60);
  return `${m}:${String(s === 60 ? 0 : s).padStart(2, "0")}/km`;
}

const formatElevation = (meters) =>
  meters == null || meters <= 0 ? null : `${num0(meters)} m D+`;

export async function renderSport(root, { state, refresh }) {
  const today = todayIso();
  const range = windowRange(today);
  const [form, events, stats, activities] = await Promise.all([
    api("get_form", { start: range.start, end: range.end }),
    api("list_events", { when: "upcoming", today }),
    api("sport_stats", { start: range.start, end: range.end }),
    api("list_activities", { start: range.start, end: range.end, limit: 200 }),
  ]);
  if (today !== todayIso()) return; // the day rolled over while loading

  const sub = document.getElementById("sport-sub");
  if (sub) sub.textContent = range.label;

  root.className = "sport-view";
  root.replaceChildren(
    windowCard(range, today, refresh),
    el("div", { class: "sport-dashboard" }, [
      formCard(form, range, today),
      goalCard(events, today),
      statsCard(stats, range),
      loadChartCard(stats, range),
    ]),
    activitiesCard(activities, stats, range, { refresh }),
  );
}

// ---- the window selector ---------------------------------------------------

function windowCard(range, today, refresh) {
  const card = el("section", { class: "card sport-window", "aria-labelledby": "sport-window-h" },
    el("h2", { id: "sport-window-h" }, "Période"));
  const presets = el("div", { class: "sport-filters", role: "group", "aria-label": "Périodes rapides" },
    PRESETS.map((preset) => el("button", {
      type: "button",
      class: `sport-filter${sportWindow.preset === preset.id ? " active" : ""}`,
      "aria-pressed": String(sportWindow.preset === preset.id),
      onclick: () => {
        sportWindow = { preset: preset.id };
        saveWindow();
        refresh();
      },
    }, preset.label)));
  const startInput = el("input", {
    id: "sport-window-start", type: "date", value: range.start, max: today, required: true,
  });
  const endInput = el("input", {
    id: "sport-window-end", type: "date", value: range.end, max: today, required: true,
  });
  const error = el("p", { class: "form-error", role: "alert" });
  const apply = el("button", {
    type: "button",
    class: "sport-filter sport-window-apply",
    onclick: () => {
      const start = startInput.value;
      const end = endInput.value;
      if (!isIsoDate(start) || !isIsoDate(end)) {
        error.textContent = "Choisis deux dates valides.";
        return;
      }
      if (start > end) {
        error.textContent = "Le début doit précéder la fin.";
        return;
      }
      if (end > today) {
        error.textContent = "La fin ne peut pas être dans le futur.";
        return;
      }
      error.textContent = "";
      sportWindow = { preset: "custom", start, end };
      saveWindow();
      refresh();
    },
  }, "Appliquer");
  card.append(
    presets,
    el("div", { class: "sport-window-custom" },
      el("div", { class: "field" },
        el("label", { for: "sport-window-start" }, "Du"), startInput),
      el("div", { class: "field" },
        el("label", { for: "sport-window-end" }, "Au"), endInput),
      apply),
    error,
    el("p", { class: "muted" }, `Période affichée : ${range.label}.`),
  );
  return card;
}

// ---- dashboard ------------------------------------------------------------

function formCard(form, range, today) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-form-h" },
    el("h2", { id: "sport-form-h" }, "Forme"));
  if (!form.ok) {
    card.append(el("p", { class: "note warn" }, form.error));
    return card;
  }
  const latest = form.latest;
  if (!latest) {
    card.append(el("p", { class: "muted" },
      "Pas encore d'activité importée : la forme se calcule à partir du journal."));
    return card;
  }
  // The three numbers, each named: CTL is fitness, ATL fatigue, TSB the balance
  // carried into the window's last day. A bare "12 / 30 / -18" teaches nothing.
  card.append(
    el("dl", { class: "sport-form-figures" },
      formFigure("Forme (CTL)", latest.ctl, "fitness sur ~6 semaines"),
      formFigure("Fatigue (ATL)", latest.atl, "charge des ~7 derniers jours"),
      formFigure("Fraîcheur (TSB)", latest.tsb, "forme moins fatigue", true)),
    el("p", { class: "muted" }, form.sentence ?? ""),
  );
  if (range.end !== today) {
    card.append(el("p", { class: "muted" },
      `Chiffres au ${dateLabel(range.end)} — la période ne finit pas aujourd'hui.`));
  }
  if (form.series?.length > 1) card.append(formChart(form.series, range));
  if (form.warmup_incomplete) {
    card.append(el("p", { class: "muted" },
      "Historique court : la CTL monte encore de sa valeur de départ, lisez-la comme une tendance."));
  }
  if (form.mixed_methods_warning) {
    card.append(el("p", { class: "note warn" }, form.mixed_methods_warning));
  }
  return card;
}

function formFigure(label, value, hint, signed = false) {
  const rounded = Math.round(value ?? 0);
  const text = signed && rounded > 0 ? `+${rounded}` : `${rounded}`;
  return el("div", { class: "sport-form-figure" },
    el("dt", {}, label),
    el("dd", { class: "num" }, el("strong", {}, text)),
    el("dd", { class: "muted" }, hint));
}

/** CTL over the window as a line, with the window's dates under it. */
function formChart(series, range) {
  const ns = "http://www.w3.org/2000/svg";
  const W = 320;
  const H = 72;
  const pad = 6;
  const values = series.map((point) => point.ctl);
  const max = Math.max(1, ...values);
  const x = (index) => pad + (index * (W - 2 * pad)) / (series.length - 1);
  const y = (value) => H - pad - (value / max) * (H - 2 * pad);
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "sport-spark sport-chart-line");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(ns, "polyline");
  line.setAttribute("points", series.map((point, index) =>
    `${x(index).toFixed(1)},${y(point.ctl).toFixed(1)}`).join(" "));
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "2");
  line.setAttribute("stroke-linecap", "round");
  line.setAttribute("stroke-linejoin", "round");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  svg.append(line);
  return el("figure", { class: "sport-chart" },
    svg,
    el("figcaption", { class: "muted sport-chart-dates" },
      el("span", {}, dateLabel(series[0].date ?? range.start)),
      el("span", {}, `CTL max ${num0(max)}`),
      el("span", {}, dateLabel(series[series.length - 1].date ?? range.end))));
}

function goalCard(events, today) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-goal-h" },
    el("h2", { id: "sport-goal-h" }, "Objectif"));
  if (!events.ok) {
    card.append(el("p", { class: "note warn" }, events.error));
    return card;
  }
  const goal = events.next_a_event ?? events.events?.[0];
  if (!goal) {
    card.append(el("p", { class: "muted" },
      "Pas d'objectif déclaré. Dites au coach ce que vous préparez — un trail, une course, une sortie longue — et il construira le plan à rebours."));
    return card;
  }
  const days = goal.days_away;
  const countdown = days == null ? "" :
    days === 0 ? "C'est aujourd'hui !" :
    days === 1 ? "Demain" :
    `Dans ${days} jours`;
  const facts = [
    goal.distance_km ? `${num1(goal.distance_km)} km` : null,
    goal.elevation_m ? `${num0(goal.elevation_m)} m D+` : null,
    goal.priority ? `priorité ${goal.priority}` : null,
  ].filter(Boolean);
  card.append(
    el("p", { class: "sport-goal-name" }, el("strong", {}, goal.name)),
    el("p", { class: "num sport-goal-countdown" }, countdown),
    el("p", { class: "muted" }, `Le ${dateLabel(goal.event_date)}${facts.length ? ` · ${facts.join(" · ")}` : ""}`),
  );
  if (events.weeks_to_next_a_event != null && days > 14) {
    card.append(el("p", { class: "muted" },
      `Soit ${num1(events.weeks_to_next_a_event)} semaines de préparation.`));
  }
  return card;
}

function statsCard(stats, range) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-stats-h" },
    el("h2", { id: "sport-stats-h" }, `Statistiques — ${range.label}`));
  if (!stats.ok) {
    card.append(el("p", { class: "note warn" }, stats.error));
    return card;
  }
  if (!stats.count) {
    card.append(el("p", { class: "muted" }, "Aucune activité sur la période."));
    return card;
  }
  // The total only means something next to what it is made of: power TSS,
  // pace rTSS and hrTSS are different quantities on the same scale.
  const methods = Object.entries(stats.by_method ?? {})
    .map(([method, count]) => `${count} × ${methodLabel(method)}`);
  card.append(
    el("p", { class: "sport-load-total num" },
      el("strong", {}, num0(stats.total_tss)), " TSS"),
    el("p", { class: "muted" },
      `${stats.count} activité${stats.count > 1 ? "s" : ""}${methods.length ? ` — ${methods.join(", ")}` : ""}`),
  );
  if (stats.unscored) {
    card.append(el("p", { class: "muted" },
      `${stats.unscored} non comptée${stats.unscored > 1 ? "s" : ""} : sans seuil sur le fichier, `
      + "une activité ne peut pas être notée — le coach peut enregistrer vos seuils."));
  }
  if (stats.mixed_methods_warning) {
    card.append(el("p", { class: "note warn" }, stats.mixed_methods_warning));
  }
  const families = Object.entries(stats.by_sport ?? {}).sort((a, b) => b[1].count - a[1].count);
  if (families.length) {
    card.append(el("ul", { class: "sport-stats-list", role: "list" },
      families.map(([family, figures]) => statRow(family, figures))));
  }
  return card;
}

function statRow(family, figures) {
  const facts = [
    `${figures.count} séance${figures.count > 1 ? "s" : ""}`,
    figures.distance_m != null ? `${num1(figures.distance_m / 1000)} km` : null,
    figures.duration_s != null ? formatDuration(figures.duration_s) : null,
    figures.elevation_gain_m > 0 ? `${num0(figures.elevation_gain_m)} m D+` : null,
    figures.scored ? `${num0(figures.total_tss)} TSS` : null,
  ].filter(Boolean);
  const partial = [
    figures.distance_missing ? `distance : ${figures.distance_missing}` : null,
    figures.duration_missing ? `durée : ${figures.duration_missing}` : null,
    figures.elevation_missing ? `D+ : ${figures.elevation_missing}` : null,
  ].filter(Boolean);
  return el("li", { class: "sport-stat-row" },
    el("div", { class: "sport-row-title" },
      el("span", { class: `sport-badge sport-badge-${family}` }, sportLabel(family)),
      el("span", { class: "sport-row-facts num muted" }, facts.join(" · "))),
    partial.length
      ? el("p", { class: "muted sport-stat-partial" },
        `Donnée manquante sur : ${partial.join(", ")} activité(s).`)
      : null);
}

function loadChartCard(stats, range) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-load-h" },
    el("h2", { id: "sport-load-h" }, `Charge — ${range.label}`));
  if (!stats.ok) {
    card.append(el("p", { class: "note warn" }, stats.error));
    return card;
  }
  if (!stats.count) {
    card.append(el("p", { class: "muted" }, "Aucune activité sur la période."));
    return card;
  }
  card.append(loadBars(stats.daily ?? [], range));
  card.append(el("p", { class: "muted" },
    stats.unscored
      ? `Barres = TSS par jour ; point orange = activité non notée (${stats.unscored}).`
      : "Barres = TSS par jour ; les jours sans activité restent vides."));
  if (stats.mixed_methods_warning) {
    card.append(el("p", { class: "note warn" }, stats.mixed_methods_warning));
  }
  return card;
}

/** One bar per calendar day of the window; rest days are genuinely empty. */
function loadBars(daily, range) {
  const ns = "http://www.w3.org/2000/svg";
  const byDate = new Map(daily.map((entry) => [entry.date, entry]));
  const days = [];
  for (let day = range.start; day <= range.end; day = addDays(day, 1)) days.push(day);
  const W = 320;
  const H = 72;
  const pad = 4;
  const max = Math.max(1, ...days.map((day) => byDate.get(day)?.tss ?? 0));
  const step = (W - 2 * pad) / days.length;
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "sport-spark sport-bars");
  svg.setAttribute("aria-hidden", "true");
  days.forEach((day, index) => {
    const entry = byDate.get(day);
    const tss = entry?.tss ?? 0;
    const height = (tss / max) * (H - 2 * pad);
    if (height > 0) {
      const rect = document.createElementNS(ns, "rect");
      rect.setAttribute("x", (pad + index * step).toFixed(2));
      rect.setAttribute("y", (H - pad - height).toFixed(2));
      rect.setAttribute("width", Math.max(step - 0.5, 0.5).toFixed(2));
      rect.setAttribute("height", height.toFixed(2));
      rect.setAttribute("class", "sport-bar");
      svg.append(rect);
    } else if (entry?.unscored) {
      // An unscored activity is not a rest day: mark the day instead of
      // leaving a bar-free gap that reads as one.
      const dot = document.createElementNS(ns, "circle");
      dot.setAttribute("cx", (pad + index * step + step / 2).toFixed(2));
      dot.setAttribute("cy", (H - pad - 1.5).toFixed(2));
      dot.setAttribute("r", "1.6");
      dot.setAttribute("class", "sport-bar-unscored");
      svg.append(dot);
    }
  });
  return el("figure", { class: "sport-chart" },
    svg,
    el("figcaption", { class: "muted sport-chart-dates" },
      el("span", {}, dateLabel(range.start)),
      el("span", {}, dateLabel(range.end))));
}

const METHOD_LABELS = {
  power: "TSS puissance",
  power_avg: "TSS puissance moy.",
  pace: "rTSS allure",
  vma: "rTSS VMA",
  hr: "hrTSS",
  none: "non noté",
};
const methodLabel = (method) => METHOD_LABELS[method] ?? method;

// ---- activities -----------------------------------------------------------

function activitiesCard(activities, stats, range, { refresh }) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-log-h" },
    el("header", {},
      el("h2", { id: "sport-log-h" }, `Activités — ${range.label}`),
      filterButtons(refresh)));
  if (!activities.ok) {
    card.append(el("p", { class: "note warn" }, activities.error));
    return card;
  }
  const all = activities.activities ?? [];
  const shown = sportFilter ? all.filter((a) => a.sport === sportFilter) : all;
  if (!all.length) {
    card.append(el("p", { class: "muted" },
      "Aucune activité importée sur la période. Demandez au coach d'importer vos séances Garmin depuis le chat : elles apparaîtront ici, tous sports confondus."));
    return card;
  }
  if (!shown.length) {
    card.append(el("p", { class: "muted" }, "Aucune activité de ce sport sur la période."));
    return card;
  }
  card.append(
    el("ul", { class: "sport-list", role: "list" },
      shown.map((activity) => activityRow(activity))),
  );
  if (activities.truncated) {
    const total = stats.ok ? stats.count : null;
    card.append(el("p", { class: "muted" },
      total != null && total > all.length
        ? `Les ${all.length} plus récentes sur ${total} — réduis la période pour tout voir.`
        : `Liste limitée aux ${all.length} plus récentes.`));
  }
  return card;
}

function filterButtons(refresh) {
  const options = [[null, "Tous"], ["cycling", "Vélo"], ["running", "Course"], ["skiing", "Ski"]];
  return el("div", { class: "sport-filters", role: "group", "aria-label": "Filtrer par sport" },
    options.map(([value, label]) => el("button", {
      type: "button",
      class: `sport-filter${sportFilter === value ? " active" : ""}`,
      "aria-pressed": String(sportFilter === value),
      onclick: () => { sportFilter = value; refresh(); },
    }, label)));
}

function activityRow(activity) {
  const load = activity.load ?? {};
  const facts = [
    formatDuration(activity.duration_s),
    formatDistance(activity.distance_m),
    formatElevation(activity.elevation_gain_m),
    activity.sport === "running" ? formatPace(activity.duration_s, activity.distance_m) : null,
    activity.avg_hr ? `${num0(activity.avg_hr)} bpm` : null,
  ].filter(Boolean);
  const tss = load.tss;
  return el("li", { class: "sport-row" },
    el("div", { class: "sport-row-main" },
      el("div", { class: "sport-row-title" },
        el("span", { class: `sport-badge sport-badge-${activity.sport ?? "unknown"}` },
          sportLabel(activity.sport)),
        el("span", { class: "sport-row-name" }, activity.name ?? sportLabel(activity.sport))),
      el("div", { class: "sport-row-facts num muted" },
        `${dateLabel(activity.local_date)} · ${facts.join(" · ")}`)),
    el("div", { class: "sport-row-tss num" },
      tss != null
        ? [el("strong", {}, num0(tss)), el("span", { class: "muted" }, ` ${methodLabel(load.method)}`)]
        : el("span", { class: "muted" }, "non notée")));
}
