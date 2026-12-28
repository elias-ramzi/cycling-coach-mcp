// Sport: the training log across every sport. The dashboard leads — form
// (CTL/ATL/TSB), the objective it is built toward, and the week's load — with
// the imported activities below, filterable by sport family. Every figure
// comes from the coach layer's own arithmetic; this view never adds up a
// number the server could have computed.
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
  other: "Autre",
};
const sportLabel = (sport) => SPORT_LABELS[sport] ?? "?";

/** The sport filter, kept across refreshes; null means every family. */
let sportFilter = null;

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
  const formStart = addDays(today, -41); // six weeks of form, today included
  const weekStart = addDays(today, -6);
  const logStart = addDays(today, -29);
  const [form, events, load, activities] = await Promise.all([
    api("get_form", { start: formStart, end: today }),
    api("list_events", { when: "upcoming", today }),
    api("compute_load", { start: weekStart, end: today }),
    api("list_activities", { start: logStart, end: today, limit: 50 }),
  ]);
  if (today !== todayIso()) return; // the day rolled over while loading

  const sub = document.getElementById("sport-sub");
  if (sub) sub.textContent = "";

  const cards = [
    formCard(form),
    goalCard(events, today),
    loadCard(load, weekStart, today),
  ];
  root.className = "sport-view";
  root.replaceChildren(
    el("div", { class: "sport-dashboard" }, cards),
    activitiesCard(activities, { refresh }),
  );
}

// ---- dashboard ------------------------------------------------------------

function formCard(form) {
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
  // carried into today. A bare "12 / 30 / -18" teaches nothing.
  card.append(
    el("dl", { class: "sport-form-figures" },
      formFigure("Forme (CTL)", latest.ctl, "fitness sur ~6 semaines"),
      formFigure("Fatigue (ATL)", latest.atl, "charge des ~7 derniers jours"),
      formFigure("Fraîcheur (TSB)", latest.tsb, "forme moins fatigue", true)),
    el("p", { class: "muted" }, form.sentence ?? ""),
  );
  if (form.series?.length > 1) card.append(formSparkline(form.series));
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

/** CTL over the window as a line: glanceable, decorative — the figures carry the meaning. */
function formSparkline(series) {
  const ns = "http://www.w3.org/2000/svg";
  const W = 200;
  const H = 56;
  const pad = 6;
  const values = series.map((point) => point.ctl);
  const max = Math.max(1, ...values);
  const x = (index) => pad + (index * (W - 2 * pad)) / (series.length - 1);
  const y = (value) => H - pad - (value / max) * (H - 2 * pad);
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "sport-spark");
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
  return svg;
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

function loadCard(load, weekStart, today) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-load-h" },
    el("h2", { id: "sport-load-h" }, "Charge — 7 derniers jours"));
  if (!load.ok) {
    card.append(el("p", { class: "note warn" }, load.error));
    return card;
  }
  if (!load.count) {
    card.append(el("p", { class: "muted" }, "Aucune activité sur les 7 derniers jours."));
    return card;
  }
  // The total only means something next to what it is made of: power TSS,
  // pace rTSS and hrTSS are different quantities on the same scale.
  const methods = Object.entries(load.by_method ?? {})
    .map(([method, count]) => `${count} × ${methodLabel(method)}`);
  card.append(
    el("p", { class: "sport-load-total num" },
      el("strong", {}, num0(load.total_tss)), " TSS"),
    el("p", { class: "muted" },
      `${load.count} activité${load.count > 1 ? "s" : ""}${methods.length ? ` — ${methods.join(", ")}` : ""}`),
  );
  if (load.unscored) {
    card.append(el("p", { class: "muted" },
      `${load.unscored} non comptée${load.unscored > 1 ? "s" : ""} : sans seuil sur le fichier, `
      + "une activité ne peut pas être notée — le coach peut enregistrer vos seuils."));
  }
  if (load.mixed_methods_warning) {
    card.append(el("p", { class: "note warn" }, load.mixed_methods_warning));
  }
  return card;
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

function activitiesCard(activities, { refresh }) {
  const card = el("section", { class: "card", "aria-labelledby": "sport-log-h" },
    el("header", {},
      el("h2", { id: "sport-log-h" }, "Activités — 30 derniers jours"),
      filterButtons(refresh)));
  if (!activities.ok) {
    card.append(el("p", { class: "note warn" }, activities.error));
    return card;
  }
  const all = activities.activities ?? [];
  const shown = sportFilter ? all.filter((a) => a.sport === sportFilter) : all;
  if (!all.length) {
    card.append(el("p", { class: "muted" },
      "Aucune activité importée pour l'instant. Demandez au coach d'importer vos séances Garmin depuis le chat : elles apparaîtront ici, tous sports confondus."));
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
    card.append(el("p", { class: "muted" }, "Liste limitée aux 50 plus récentes."));
  }
  return card;
}

function filterButtons(refresh) {
  const options = [[null, "Tous"], ["cycling", "Vélo"], ["running", "Course"]];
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
