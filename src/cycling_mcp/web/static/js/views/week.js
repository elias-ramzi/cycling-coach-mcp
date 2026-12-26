// Semaine: the week is where the deficit is judged, never a single day.
// The chart leads — seven days against their own targets — with the averages
// beside it and the weight trend on the 7-day mean rather than the scale.
import {
  DAY_TYPES, addDays, api, dateLabel, el, kcal, mondayOf, num0, num1, rangeLabel, shortDay, todayIso, weighButton,
} from "../ui.js";

// The views' own stylesheet. index.html and app.css are not ours to edit, so
// the link is injected here — once, whichever of the two views loads first.
function injectStyles() {
  if (document.getElementById("week-foods-style")) return;
  const link = document.createElement("link");
  link.id = "week-foods-style";
  link.rel = "stylesheet";
  link.href = "js/views/week-foods.css";
  document.head.appendChild(link);
}
injectStyles();

/** A signed number with a real minus sign, as the rest of the app writes it. */
const signed = (value, format = num0) => `${value > 0 ? "+" : value < 0 ? "−" : ""}${format(Math.abs(value))}`;

export async function renderWeek(root, { state, setDate, refresh }) {
  const start = state.week;
  const end = addDays(start, 6);
  const [week, goal] = await Promise.all([api("week_summary", { start, end }), api("get_goal")]);
  if (start !== state.week) return; // stepped to another week while this one loaded
  const thisWeek = mondayOf(todayIso());
  document.getElementById("h-semaine").textContent =
    start === thisWeek ? "Cette semaine" : start === addDays(thisWeek, -7) ? "Semaine dernière" : `Semaine du ${dateLabel(start)}`;
  document.getElementById("week-sub").textContent = rangeLabel(start, end);
  if (!week.ok) {
    root.replaceChildren(el("p", { class: "note warn" }, week.error));
    return;
  }
  root.className = "week-view";
  root.replaceChildren(
    ...(start === thisWeek ? [] : [el("div", { class: "week-nav" },
      el("button", {
        type: "button",
        class: "link-button",
        onclick: () => { state.week = thisWeek; refresh(); },
      }, "Revenir à cette semaine"))]),
    el("div", { class: "columns" },
      averagesCard(week),
      el("div", { class: "main-column" }, daysCard(week, setDate)),
      weightCard(week, goal),
    ),
  );
}

function averagesCard(week) {
  const a = week.averages ?? {};
  const card = el("section", { class: "card", "aria-labelledby": "week-avg-h" },
    el("h2", { id: "week-avg-h" }, "Moyennes par jour"));
  if (!a.logged_days) {
    card.append(el("p", { class: "muted" }, "Rien de noté cette semaine."));
    return card;
  }
  // A day with nothing noted is left out of the mean, never counted as zero.
  const stat = (label, key, unit) => {
    const value = a[`${key}_per_day`];
    const target = a[`target_${key}_per_day`];
    const delta = a[`${key}_vs_target_per_day`];
    return el("div", { class: "week-stat" },
      el("dt", {}, label),
      el("dd", { class: "num" },
        el("strong", {}, `${num0(value)} ${unit}`),
        target != null ? el("span", { class: "muted" }, ` / ${num0(target)}`) : null,
        delta != null ? el("span", { class: "week-delta" }, `${signed(delta)} ${unit}/j`) : null),
    );
  };
  const unlogged = week.unlogged_days?.length ?? 0;
  const notes = [
    el("p", { class: "muted" },
      `Sur ${a.logged_days === 1 ? "le seul jour noté" : `les ${a.logged_days} jours notés`}`
      + (unlogged ? ` — ${unlogged === 1 ? "1 jour vide exclu" : `${unlogged} jours vides exclus`}` : "")
      + "."),
  ];
  if (week.cost?.total) {
    const unpriced = week.cost.unpriced_entries ?? 0;
    notes.push(el("p", { class: "muted num" },
      `Coût connu : ${num1(week.cost.total)} €`
      + (unpriced ? ` (${unpriced === 1 ? "1 entrée sans prix" : `${unpriced} entrées sans prix`})` : "")));
  }
  // An estimate that never stated a macro makes the average a minimum, not a figure.
  const missing = [a.protein_g_missing_entries ? "protéines" : null, a.fiber_g_missing_entries ? "fibres" : null]
    .filter(Boolean);
  if (missing.length) {
    notes.push(el("p", { class: "muted" },
      missing.length === 2
        ? "Des estimations libres ne précisent ni leurs protéines ni leurs fibres : ces moyennes sont des minimums."
        : `Des estimations libres ne précisent pas leurs ${missing[0]} : cette moyenne est un minimum.`));
  }
  notes.push(el("p", { class: "muted" }, "La semaine se juge sur la moyenne, jamais sur un jour isolé."));
  card.append(
    el("dl", { class: "week-stats" },
      stat("Calories", "kcal", "kcal"),
      stat("Protéines", "protein_g", "g"),
      stat("Fibres", "fiber_g", "g")),
    ...notes,
  );
  return card;
}

function daysCard(week, setDate) {
  const days = week.days ?? [];
  const today = todayIso();
  const hasTargets = days.some((day) => day.targets);
  const card = el("section", { class: "card", "aria-labelledby": "week-days-h" },
    el("header", {},
      el("h2", { id: "week-days-h" }, "Calories par jour"),
      hasTargets ? el("span", { class: "legend muted" },
        el("span", { class: "week-target-sample", "aria-hidden": "true" }), "objectif") : null));
  if (!(week.averages?.logged_days || hasTargets)) {
    card.append(el("p", { class: "muted" },
      "Rien de noté cette semaine : chaque jour rempli apparaîtra ici, contre son objectif."));
    return card;
  }
  const max = Math.max(1, ...days.map((day) => Math.max(day.totals?.kcal ?? 0, day.targets?.kcal ?? 0)));
  const share = (value) => `${Math.round((value / max) * 1000) / 10}%`;
  // The chart's descriptive headline: what the week comes to, before the detail.
  const avg = week.averages?.kcal_per_day;
  const delta = week.averages?.kcal_vs_target_per_day;
  if (avg != null) {
    card.append(el("p", { class: "week-headline" },
      el("strong", { class: "num" }, `${num0(avg)} kcal`),
      " par jour en moyenne",
      delta == null ? "."
        : delta === 0 ? ", pile sur l'objectif."
        : `, ${num0(Math.abs(delta))} kcal ${delta < 0 ? "sous" : "au-dessus de"} l'objectif.`));
  }
  card.append(
    el("ul", { class: "week-chart", role: "list" },
      days.map((day) => dayColumn(day, { today, share, setDate }))),
    el("p", { class: "muted" }, "Touchez un jour pour l'ouvrir. Un jour sans barre n'a rien de noté."),
  );
  return card;
}

function dayColumn(day, { today, share, setDate }) {
  const eaten = day.totals?.kcal;
  const target = day.targets?.kcal;
  const diff = day.difference?.kcal;
  const type = day.day_type && day.day_type !== "rest" ? DAY_TYPES[day.day_type] ?? day.day_type : "";
  const isToday = day.date === today;
  // The whole column is the button; its label carries what the chart shows.
  const spoken = [
    `${shortDay(day.date)}${isToday ? ", aujourd'hui" : ""}`,
    type,
    day.logged ? kcal(eaten) : "rien de noté",
    target ? `objectif ${kcal(target)}` : null,
    diff != null && diff !== 0 ? `${num0(Math.abs(diff))} kcal ${diff < 0 ? "sous" : "au-dessus de"} l'objectif` : null,
    diff === 0 ? "pile sur l'objectif" : null,
  ].filter(Boolean).join(", ");
  return el("li", {}, el("button", {
    type: "button",
    class: `week-col${isToday ? " today" : ""}${day.logged ? "" : " empty"}`,
    onclick: () => { setDate(day.date); location.hash = "#/aujourdhui"; },
    "aria-label": spoken,
  },
    el("span", { class: "week-col-track", "aria-hidden": "true" },
      day.logged ? el("span", { class: "week-col-bar", style: { "--h": share(eaten) } }) : null,
      target ? el("span", { class: "week-col-target", style: { "--at": share(target) } }) : null),
    el("span", { class: "week-col-day" }, shortDay(day.date)),
    el("span", { class: "week-col-figures num" },
      el("span", { class: "week-col-value" }, day.logged ? num0(eaten) : "–"),
      el("span", { class: "week-col-delta" }, diff != null ? signed(diff) : "")),
    type ? el("span", { class: "week-col-type" }, type) : null,
  ));
}

function weightCard(week, goal) {
  const weight = goal.ok ? goal.current_weight : null;
  const active = goal.ok ? goal.active : null;
  const trend = week.weight_trend ?? {};
  const perWeek = trend.kg_per_week;
  const card = el("section", { class: "card week-weight", "aria-labelledby": "week-weight-h" },
    el("header", {},
      el("h2", { id: "week-weight-h" }, "Poids"),
      weighButton()),
    el("p", { class: "week-weight-now" }, weight
      ? [el("strong", { class: "num" }, `${num1(weight.value_kg)} kg`),
        el("span", { class: "muted" }, ` le ${dateLabel(weight.effective_date)}`)]
      : el("span", { class: "muted" }, "Pas encore de pesée")));
  // The trend rides the moving mean, not the scale: one morning is water and glycogen.
  if (perWeek != null) {
    card.append(
      el("p", { class: "week-trend num" },
        el("strong", {}, `${signed(perWeek, num1)} kg`), " par semaine",
        trend.goal_kg_per_week != null
          ? el("span", { class: "muted" }, ` (objectif ${signed(trend.goal_kg_per_week, num1)})`)
          : null),
      trend.latest_mean_kg != null
        ? el("p", { class: "muted num" }, `Moyenne sur ${trend.moving_average_days ?? 7} jours : ${num1(trend.latest_mean_kg)} kg`)
        : null);
  } else {
    card.append(el("p", { class: "muted" }, (trend.weigh_ins_in_window ?? 0) < 2
      ? "Pas assez de pesées pour lire une tendance : le rythme compte plus que la précision."
      : "Pas de tendance lisible sur cette semaine."));
  }
  if (trend.moving_average?.length >= 2) card.append(sparkline(trend.moving_average));
  const aims = [];
  if (active?.milestone_weight_kg) {
    aims.push(`Palier ${num1(active.milestone_weight_kg)} kg`
      + (goal.to_milestone_kg > 0 ? ` — encore ${num1(goal.to_milestone_kg)} kg` : ""));
  }
  if (active?.target_weight_kg) {
    aims.push(`Objectif ${num1(active.target_weight_kg)} kg`
      + (goal.to_go_kg > 0 ? ` — encore ${num1(goal.to_go_kg)} kg` : ""));
  }
  if (aims.length) card.append(el("p", { class: "muted num" }, aims.join(" · ")));
  return card;
}

/** The moving mean as a line: glanceable, and decorative — the text carries the meaning. */
function sparkline(points) {
  const ns = "http://www.w3.org/2000/svg";
  const W = 200;
  const H = 56;
  const pad = 6;
  const values = points.map((point) => point.mean_kg);
  const min = Math.min(...values);
  const span = Math.max(...values) - min || 1;
  const x = (index) => pad + (index * (W - 2 * pad)) / (points.length - 1);
  const y = (value) => H - pad - ((value - min) / span) * (H - 2 * pad);
  const svg = document.createElementNS(ns, "svg");
  svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
  svg.setAttribute("class", "week-spark");
  svg.setAttribute("aria-hidden", "true");
  const line = document.createElementNS(ns, "polyline");
  line.setAttribute("points", points.map((point, index) =>
    `${x(index).toFixed(1)},${y(point.mean_kg).toFixed(1)}`).join(" "));
  line.setAttribute("fill", "none");
  line.setAttribute("stroke", "currentColor");
  line.setAttribute("stroke-width", "2");
  line.setAttribute("stroke-linecap", "round");
  line.setAttribute("stroke-linejoin", "round");
  line.setAttribute("vector-effect", "non-scaling-stroke");
  const dot = document.createElementNS(ns, "circle");
  dot.setAttribute("cx", x(points.length - 1).toFixed(1));
  dot.setAttribute("cy", y(values[values.length - 1]).toFixed(1));
  dot.setAttribute("r", "3");
  dot.setAttribute("fill", "currentColor");
  svg.append(line, dot);
  return svg;
}
