// Jour: what is left today, and the four meals. Adding starts from a meal:
// one tap on a usual meal or a frequent food (the chips inside the meal in
// progress), or the add panel from the button at the bottom of each card.
import {
  DAY_TYPES, SLOTS, api, dateLabel, el, field, foodName, fullDate, grams, icon, kcal, num0, num1,
  numberInput, numberOf, openForm, parseIso, problem, slotLabel, slotPhrase, slotSelect, toast,
  todayIso, weighButton,
} from "../ui.js";
import { ensureStyles, logQuickFood, logSavedMeal, openAdd, recentlyLogged } from "../add.js";

const MACROS = [
  ["protein_g", "Protéines"],
  ["fiber_g", "Fibres"],
];
/** Days whose effort the usual targets know nothing about. */
const HARD_DAYS = ["big_session", "race", "race_eve"];

export async function renderToday(root, { state, refresh }) {
  ensureStyles();
  const date = state.date;
  const [day, meals, goal, recent] = await Promise.all([
    api("day_summary", { date_str: date }),
    api("list_meals"),
    api("get_goal"),
    // The same call the add panel makes: the day page offers those foods as chips.
    api("recent_foods", { until: date }),
  ]);
  if (date !== state.date) return; // stepped to another day while this one loaded
  if (!day.ok) {
    root.replaceChildren(el("p", { class: "note warn" }, day.error));
    return;
  }
  const type = day.day_type ?? day.inferred_day_type;
  const typeLabel = DAY_TYPES[type] ?? type;
  // "Hier" needs its date under it; "Sam. 12 déc." already is one.
  const near = Math.abs(parseIso(date) - parseIso(todayIso())) < 36 * 3600 * 1000;
  document.getElementById("day-sub").textContent = near
    ? [fullDate(date), type === "rest" ? null : typeLabel].filter(Boolean).join(" · ")
    : typeLabel;
  const isToday = date === todayIso();
  root.className = "columns";
  root.replaceChildren(
    summaryCard(day, type, refresh),
    el("div", { class: "main-column" }, SLOTS.map(([slot]) =>
      mealCard(day, slot, meals.ok ? meals.meals : [], recent.ok ? recent.foods : [], refresh, isToday))),
    weightCard(goal),
  );
}

// ---- what is left -----------------------------------------------------------

function summaryCard(day, type, refresh) {
  const card = el("section", { class: "card summary", "aria-label": "Ce qu'il reste" });
  const { targets, totals, remaining } = day;
  if (!targets) {
    card.append(
      el("p", { class: "hero" }, el("strong", { class: "num" }, num0(totals.kcal)), " kcal mangées"),
      el("p", { class: "muted" }, "Fixez vos objectifs une fois, ils serviront aussi les jours suivants."),
      el("button", { type: "button", class: "primary", onclick: () => editTargets(day, refresh) }, "Fixer mes objectifs"),
    );
    return card;
  }
  const over = remaining.kcal < 0;
  card.append(
    el("div", { class: `macro${over ? " over" : ""}`, dataset: { macro: "kcal" } },
      el("p", { class: "hero" }, el("strong", { class: "num" }, num0(Math.abs(remaining.kcal))), over ? " kcal au-dessus" : " kcal restantes"),
      meter("Calories", totals.kcal, targets.kcal),
      // Consumed and target named, so the two numbers cannot be swapped in reading.
      el("p", { class: "muted num" }, `${num0(totals.kcal)} mangées · objectif ${num0(targets.kcal)} kcal`),
    ),
    el("div", { class: "macros" }, MACROS.map(([key, label]) => {
      // Protein and fibre are floors, not ceilings: past the target is done, not over.
      const left = remaining[key];
      return el("div", { class: "macro", dataset: { macro: key } },
        el("p", {}, el("strong", {}, label), el("span", { class: "num" }, `${num0(totals[key])}/${num0(targets[key])} g`)),
        meter(label, totals[key], targets[key]),
        el("p", { class: "muted num" }, left > 0 ? `encore ${num0(left)} g` : "objectif atteint"),
      );
    })),
  );
  const carried = targets.source === "carried";
  if (carried && HARD_DAYS.includes(type)) {
    card.append(el("div", { class: "notice" },
      el("p", {}, `${DAY_TYPES[type]} : vos objectifs habituels ne comptent pas cet effort.`),
      el("button", { type: "button", onclick: () => editTargets(day, refresh) }, "Adapter les objectifs"),
    ));
  }
  for (const text of caveats(totals)) card.append(el("p", { class: "note" }, text));
  card.append(el("p", { class: "card-foot muted" },
    carried ? `Objectifs du ${dateLabel(targets.carried_from)}` : "Objectifs de ce jour",
    el("button", { type: "button", class: "inline-link", onclick: () => editTargets(day, refresh) }, "Modifier"),
  ));
  return card;
}

function meter(label, value, max) {
  const share = max > 0 ? Math.min(100, (value / max) * 100) : 100;
  return el("div", {
    class: "meter",
    role: "meter",
    "aria-label": label,
    "aria-valuemin": "0",
    "aria-valuemax": String(max),
    "aria-valuenow": String(Math.min(value, max)),
    "aria-valuetext": `${num0(value)} sur ${num0(max)}`,
  }, el("span", { style: { "--w": `${share}%` } }));
}

/** What makes the remainder less exact than it looks, in a line each. */
function caveats(totals) {
  const out = [];
  if (totals.protein_g_excluded) {
    out.push(`${num1(totals.protein_g_excluded)} g non comptés dans les protéines : ${totals.protein_excluded_from.join(", ")}.`);
  }
  const unknown = [];
  if (totals.protein_g_missing_entries) unknown.push("protéines");
  if (totals.fiber_g_missing_entries) unknown.push("fibres");
  if (unknown.length) out.push(`Une estimation n'indique pas ses ${unknown.join(" ni ses ")} : vous en avez peut-être mangé plus.`);
  return out;
}

async function editTargets(day, refresh) {
  const suggestion = await api("suggest_targets", { date_str: day.date });
  const proposed = suggestion.ok ? suggestion.days[0] : null;
  const s = proposed?.suggested;
  const current = day.targets ?? s ?? {};
  const inputs = {
    kcal: numberInput("kcal", { value: current.kcal, min: 500, max: 12000, required: true }),
    protein_g: numberInput("protein_g", { value: current.protein_g, max: 500, required: true }),
    fiber_g: numberInput("fiber_g", { value: current.fiber_g, max: 200, required: true }),
  };
  const same = s && Object.keys(inputs).every((key) => current[key] === s[key]);
  const type = day.day_type ?? day.inferred_day_type;
  openForm({
    title: "Objectifs",
    fields: [
      el("div", { class: "grid-3" },
        field("Calories", inputs.kcal, { error: "Entre 500 et 12 000." }),
        field("Protéines (g)", inputs.protein_g, { error: "En grammes." }),
        field("Fibres (g)", inputs.fiber_g, { error: "En grammes." }),
      ),
      s && !same
        ? el("div", { class: "notice" },
            el("p", {}, `Calcul pour ce jour : ${kcal(s.kcal)}, ${num0(s.protein_g)} g de protéines, ${num0(s.fiber_g)} g de fibres.`),
            el("button", { type: "button", onclick: () => { for (const key of Object.keys(inputs)) inputs[key].value = s[key]; } }, "Reprendre"),
          )
        : "",
      s ? el("details", {}, el("summary", {}, "D'où vient ce calcul ?"), working(proposed)) : "",
      !s ? el("p", { class: "note" }, "Complétez votre profil (taille, poids, âge) avec le coach pour obtenir une proposition.") : "",
      el("p", { class: "muted" }, !type || type === "rest"
        ? "Valables ce jour et les suivants, jusqu'au prochain changement."
        : "Valables ce jour et les prochains jours du même type."),
    ],
    onSubmit: async (data) => {
      const values = Object.fromEntries(Object.keys(inputs).map((key) => [key, numberOf(data, key)]));
      // Unchanged means "as suggested": filing the numbers back would mark them overridden.
      const asSuggested = s && Object.keys(values).every((key) => values[key] === s[key]);
      const result = await api("confirm_targets", { date_str: day.date, ...(asSuggested ? {} : values) });
      if (problem(result)) return { ok: false, error: problem(result) };
      toast("Objectifs enregistrés");
      refresh();
      return result;
    },
  });
}

/** The suggestion's own figures, line by line. The server's `steps` are for the coach. */
function working({ working: w, inputs }) {
  const line = (label, value) => [el("dt", {}, label), el("dd", { class: "num" }, value)];
  const signed = (value) => `${value > 0 ? "+" : "−"} ${kcal(Math.abs(value))}`;
  return el("dl", { class: "working" },
    line(`Au repos (${num1(inputs.weight_kg)} kg)`, kcal(w.bmr_kcal)),
    line(`Avec la vie quotidienne (× ${num1(inputs.baseline_factor)})`, kcal(w.baseline_kcal)),
    w.exercise_kcal ? line("Entraînement", signed(w.exercise_kcal)) : [],
    w.goal_adjustment_kcal ? line("Objectif de poids", signed(w.goal_adjustment_kcal)) : [],
    w.goal_adjustment_withheld_kcal ? line("Objectif de poids", "suspendu ce jour-là") : [],
    w.clamped_to_bmr ? line("Plancher", "jamais sous la dépense au repos") : [],
  );
}

// ---- the meals --------------------------------------------------------------

/** The meal in progress today: the slot of the latest entry, else the hour. */
function currentSlot(day) {
  let latest = null;
  for (const slot of day.slots ?? []) {
    const entries = [...(slot.entries ?? []), ...(slot.meals ?? []).flatMap((meal) => meal.entries)];
    for (const entry of entries) {
      if (!latest || entry.id > latest.id) latest = entry;
    }
  }
  if (latest) return latest.slot;
  const hour = new Date().getHours();
  return hour < 11 ? "breakfast" : hour < 15 ? "lunch" : hour < 18 ? "snack" : "dinner";
}

function mealCard(day, slot, savedMeals, recentFoods, refresh, isToday) {
  const data = day.slots.find((s) => s.slot === slot);
  // The quick chips live only in the meal in progress, only on today: a chip
  // inside a card cannot land in the wrong meal.
  const current = isToday && slot === currentSlot(day);
  const card = el("section", {
    class: `card meal${data ? "" : " empty"}${current ? " today-current" : ""}`,
    "aria-label": slotLabel(slot),
  },
    el("header", {},
      el("h2", {}, slotLabel(slot)),
      current ? el("span", { class: "today-now muted" }, "en ce moment") : "",
      data ? el("span", { class: "num" }, kcal(data.totals.kcal)) : "",
    ),
  );
  if (data) {
    const rows = [];
    for (const meal of data.meals ?? []) {
      rows.push(el("li", {}, el("button", { type: "button", class: "entry group", onclick: () => editGroup(meal, slot, refresh) },
        el("span", {}, meal.meal_name), el("span", { class: "muted" }, "Modifier"))));
      rows.push(...meal.entries.map((entry) => entryRow(entry, refresh)));
    }
    rows.push(...(data.entries ?? []).map((entry) => entryRow(entry, refresh)));
    card.append(el("ul", { class: "entries", role: "list" }, rows));
  }
  const quick = [];
  if (!data) {
    // The usual meal, one tap away, only while its slot is still empty.
    quick.push(...savedMeals
      .filter((meal) => meal.default_for_slot === slot)
      .slice(0, 2)
      .map((meal) => usualChip(meal, slot)));
  }
  if (current) {
    // A repeated food is one tap: the amount is the last one eaten, from the server.
    quick.push(...recentFoods.slice(0, 4).map((food) => foodChip(food, slot)));
  }
  if (quick.length) {
    card.append(el("div", { class: "today-quick", role: "group", "aria-label": `Ajout rapide ${slotPhrase(slot)}` },
      el("p", { class: "today-quick-label muted" }, "Ajout rapide"),
      ...quick));
  }
  // The whole width is the button: one clear target, where the thumb reaches.
  card.append(el("button", { type: "button", class: "today-add", onclick: () => openAdd(slot) },
    icon("plus"), `Ajouter ${slotPhrase(slot)}`));
  return card;
}

function usualChip(meal, slot) {
  return el("button", {
    type: "button",
    class: "usual",
    "aria-label": `Ajouter ${meal.name} ${slotPhrase(slot)}, ${kcal(meal.totals.kcal)}`,
    onclick: async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      if (!(await logSavedMeal(meal, slot))) button.disabled = false;
    },
  }, icon("plus"), meal.name, el("span", { class: "muted num" }, kcal(meal.totals.kcal)));
}

function foodChip(food, slot) {
  const amount = food.last_grams ?? food.default_portion_g ?? 100;
  return el("button", {
    type: "button",
    class: "today-chip",
    "aria-label": `Ajouter ${foodName(food)}, ${grams(amount)} ${slotPhrase(slot)}`,
    onclick: async (event) => {
      const button = event.currentTarget;
      button.disabled = true;
      if (!(await logQuickFood(food, amount, slot))) button.disabled = false;
    },
  }, icon("plus"), el("span", {}, foodName(food)), el("span", { class: "num" }, grams(amount)));
}

function entryRow(entry, refresh) {
  const detail = [
    entry.grams != null ? `${num0(entry.grams)} g` : null,
    entry.protein_g != null ? `${num0(entry.protein_g)} g prot.` : null,
    entry.is_estimate ? "estimation" : null,
    entry.note,
  ].filter(Boolean).join(" · ");
  // A just-logged entry flashes once, so the log says where it landed.
  const fresh = recentlyLogged.has(entry.id) ? " today-new" : "";
  return el("li", {}, el("button", { type: "button", class: `entry${fresh}`, onclick: () => editEntry(entry, refresh) },
    el("span", {}, entry.label, el("span", { class: "muted num" }, detail)),
    el("span", { class: "num" }, `${entry.is_estimate ? "≈ " : ""}${num0(entry.kcal)}`),
  ));
}

/** A whole logged meal: move it, or take it out, without opening each line. */
function editGroup(meal, slot, refresh) {
  const each = async (op, body) => {
    let failure = null;
    for (const entry of meal.entries) {
      const result = await api(op, { entry_id: entry.id, ...body });
      if (!result.ok) failure ??= result;
    }
    refresh();
    return failure ?? { ok: true };
  };
  openForm({
    title: meal.meal_name,
    fields: [field("Repas", slotSelect("group-slot", slot))],
    danger: {
      label: "Supprimer",
      confirm: `Supprimer les ${meal.entries.length} aliments`,
      onClick: async () => {
        const result = await each("delete_log_entry", {});
        if (result.ok) toast(`${meal.meal_name} supprimé`);
        return result;
      },
    },
    onSubmit: async (data) => {
      if (data.get("slot") === slot) return { ok: true };
      const result = await each("edit_log_entry", { slot: data.get("slot") });
      if (result.ok) toast(`${meal.meal_name} déplacé ${slotPhrase(data.get("slot"))}`);
      return result;
    },
  });
}

function editEntry(entry, refresh) {
  const fields = [];
  if (!entry.is_estimate) {
    const amount = numberInput("grams", { value: entry.grams, min: 0.1, max: 5000, required: true });
    fields.push(field("Quantité (g)", amount, { error: "Une quantité supérieure à zéro." }));
  }
  fields.push(field("Repas", slotSelect("edit-slot", entry.slot)));
  fields.push(field("Note", el("input", { name: "note", value: entry.note ?? "", placeholder: "Facultatif" })));
  openForm({
    title: entry.label,
    fields,
    danger: {
      label: "Supprimer",
      onClick: async () => {
        const result = await api("delete_log_entry", { entry_id: entry.id });
        if (result.ok) {
          toast(`${entry.label} supprimé`);
          refresh();
        }
        return result;
      },
    },
    onSubmit: async (data) => {
      const body = { entry_id: entry.id };
      const g = numberOf(data, "grams");
      if (g !== undefined && g !== entry.grams) body.grams = g;
      if (data.get("slot") !== entry.slot) body.slot = data.get("slot");
      const note = String(data.get("note") ?? "").trim();
      if (note !== (entry.note ?? "")) {
        if (note) body.note = note;
        else body.clear = ["note"];
      }
      if (Object.keys(body).length === 1) return { ok: true };
      const result = await api("edit_log_entry", body);
      if (result.ok) {
        toast("Modifié");
        refresh();
      }
      return result;
    },
  });
}

// ---- the weight -------------------------------------------------------------

function weightCard(goal) {
  const weight = goal.ok ? goal.current_weight : null;
  return el("section", { class: "card weigh", "aria-label": "Poids" },
    el("p", {}, weight
      ? [el("strong", { class: "num" }, `${num1(weight.value_kg)} kg`), el("span", { class: "muted" }, ` le ${dateLabel(weight.effective_date)}`)]
      : el("span", { class: "muted" }, "Pas encore de pesée")),
    weighButton(),
  );
}
