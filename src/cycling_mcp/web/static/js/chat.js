// The coach chat: one conversation per day, streamed from /chat as server-sent events.
// Model output is rendered from a small markdown subset into text nodes only.
import { announce, el, icon, onDialogOpen, toast, todayIso } from "./ui.js";

const TOOL_LABELS = {
  day_summary: "lit la journée",
  week_summary: "lit la semaine",
  estimate_meal: "estime le repas",
  search_ingredients: "cherche dans la base",
  list_meals: "lit les repas",
  get_profile: "lit le profil",
  get_goal: "lit l'objectif",
  suggest_targets: "calcule les objectifs",
  get_week: "lit l'entraînement",
  log_food: "note",
  log_meal: "note le repas",
  edit_log_entry: "corrige une entrée",
  delete_log_entry: "supprime une entrée",
  add_ingredients: "ajoute à la base",
  update_ingredient: "modifie un aliment",
  save_meal: "enregistre le repas",
  confirm_targets: "enregistre les objectifs",
  log_weight: "enregistre la pesée",
  get_activities: "lit Garmin",
  get_activities_by_date: "lit Garmin",
  get_activities_fordate: "lit Garmin",
  get_activity: "lit la sortie Garmin",
  import_activities: "importe les sorties",
  list_activities: "lit le journal",
};

// Offered on the empty conversation, in the order the welcome sentence names
// them: logging first, then advice. Each is a plain message the existing
// /chat endpoint already understands — no endpoint of its own.
const STARTERS = [
  "J'ai mangé un croissant",
  "Qu'est-ce que je peux manger ce soir ?",
  "Où en est ma journée ?",
  "Comment se passe ma semaine ?",
];

const storeKey = (day) => `cuisine.chat.${day}`;

function load(day) {
  try {
    return JSON.parse(localStorage.getItem(storeKey(day))) ?? { sessionId: null, messages: [] };
  } catch {
    return { sessionId: null, messages: [] };
  }
}
function save(day, conversation) {
  try {
    localStorage.setItem(storeKey(day), JSON.stringify(conversation));
  } catch {
    /* the conversation still works; it just won't survive a reload */
  }
}

/** The chat's own stylesheet, injected here so index.html and app.css stay untouched. */
function injectStyles() {
  if (document.head.querySelector("link[data-chat-styles]")) return;
  const link = document.createElement("link");
  link.rel = "stylesheet";
  link.href = new URL("./views/chat.css", import.meta.url).href;
  link.dataset.chatStyles = "";
  document.head.appendChild(link);
}

/** Transport failures in words the athlete can act on; server messages pass through. */
function failureText(error) {
  if (error instanceof TypeError) {
    // fetch itself rejected: no connection, or the stream was cut mid-answer.
    return navigator.onLine
      ? "La connexion a été coupée. Réessayez."
      : "Hors ligne. Réessayez quand la connexion revient.";
  }
  const message = String(error?.message ?? error);
  if (message === "HTTP 401") return "Session expirée : rouvrez l'adresse avec le jeton.";
  if (/^HTTP \d+$/.test(message)) return `Le coach n'a pas répondu (${message}). Réessayez.`;
  return message;
}

export function initChat({ state, refresh }) {
  injectStyles();
  const dialog = document.getElementById("coach-dialog");
  const log = document.getElementById("chat-log");
  const form = document.getElementById("chat-form");
  const input = document.getElementById("chat-input");
  const send = form.querySelector("button[type=submit]");
  const reset = document.querySelector("[data-chat-reset]");
  const mic = document.getElementById("chat-mic");
  const speakButton = document.getElementById("chat-speak");
  // The chat follows the calendar day, not the day shown: "what can I eat
  // tonight" is always about today.
  let day = todayIso();
  let conversation = load(day);
  let busy = false;
  // Follow the bottom of the log only while the reader is near it: an answer
  // streaming in must not yank back someone who scrolled up to re-read.
  let stick = true;

  const scrollToEnd = (force = false) => {
    if (force || stick) log.scrollTop = log.scrollHeight;
  };
  log.addEventListener(
    "scroll",
    () => {
      stick = log.scrollHeight - log.scrollTop - log.clientHeight < 80;
    },
    { passive: true },
  );

  const updateSend = () => {
    send.disabled = busy || !input.value.trim();
    // One thing at a time: no dictating over the coach's answer.
    if (mic) mic.disabled = busy;
  };

  // field-sizing grows the textarea by itself where it exists; elsewhere, measure.
  const autosize = () => {
    if (CSS.supports("field-sizing", "content")) return;
    input.style.blockSize = "auto";
    input.style.blockSize = `${input.scrollHeight}px`;
  };

  // A phone keyboard shrinks the visual viewport, not the layout one, so the
  // sheet would sit under it. Report the covered height as a CSS variable;
  // chat.css lifts the sheet by it. Pinch-zoom also shrinks the viewport, so
  // only compensate at scale 1.
  const viewport = window.visualViewport;
  if (viewport) {
    const update = () => {
      if (!dialog.open || viewport.scale !== 1) return;
      const covered = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop);
      dialog.style.setProperty("--chat-kb", `${Math.round(covered)}px`);
      scrollToEnd();
    };
    viewport.addEventListener("resize", update, { passive: true });
    viewport.addEventListener("scroll", update, { passive: true });
    dialog.addEventListener("close", () => dialog.style.removeProperty("--chat-kb"));
    onDialogOpen(dialog, update);
  }

  // A phone keyboard puts a send key on the Return key when the field says so.
  input.setAttribute("enterkeyhint", "send");

  const draw = () => {
    log.replaceChildren(...conversation.messages.map((message, index) => renderMessage(message, index)));
    reset.hidden = !conversation.messages.length;
    if (!conversation.messages.length) log.append(welcome());
    stick = true;
    scrollToEnd(true);
  };

  function welcome() {
    return el(
      "div",
      { class: "chat-welcome" },
      el("div", { class: "chat-who" }, icon("coach"), el("span", {}, "Coach")),
      el("p", { class: "muted chat-welcome-text" },
        "Dites ce que vous avez mangé, le coach le note. Ou demandez-lui conseil :"),
      el("div", { class: "starters chat-suggestions" }, STARTERS.map((text) =>
        el("button", { type: "button", class: "chat-suggestion", onclick: () => ask(text) }, text))),
    );
  }

  onDialogOpen(dialog, () => {
    if (day !== todayIso()) {
      day = todayIso();
      conversation = load(day);
    }
    draw();
    updateSend();
    input.focus();
  });

  reset.addEventListener("click", () => {
    // Two steps in place of a confirm(): the button says what the second press
    // will do, and doing nothing leaves the conversation alone.
    if (!reset.dataset.armed) {
      reset.dataset.armed = "true";
      reset.textContent = "Effacer ?";
      setTimeout(() => {
        if (!reset.dataset.armed) return;
        delete reset.dataset.armed;
        reset.textContent = "Recommencer";
      }, 4000);
      return;
    }
    delete reset.dataset.armed;
    reset.textContent = "Recommencer";
    conversation = { sessionId: null, messages: [] };
    save(day, conversation);
    draw();
    input.focus();
  });

  document.addEventListener("cuisine:ask", (event) => {
    if (!dialog.open) dialog.showModal();
    input.value = event.detail;
    updateSend();
    input.focus();
  });

  input.addEventListener("keydown", (event) => {
    if (event.key !== "Enter" || event.shiftKey) return;
    event.preventDefault();
    // An IME composing a word uses Enter to confirm it, not to send.
    if (event.isComposing || event.keyCode === 229) return;
    form.requestSubmit();
  });

  input.addEventListener("input", () => {
    updateSend();
    autosize();
  });

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    ask(input.value);
  });

  // ---- voice mode: dictate to the coach, and hear its answers ----
  // Web Speech API only — no network of ours, no dependency. Chrome and
  // Safari provide the recognizer, every modern browser speechSynthesis;
  // where a piece is missing its button stays hidden and the chat works
  // exactly as before.
  const Recognition = window.SpeechRecognition ?? window.webkitSpeechRecognition;
  const synth = window.speechSynthesis;
  let recognition = null;
  let speakOn = localStorage.getItem("cuisine.chat.speak") === "1";

  if (Recognition && mic) {
    mic.hidden = false;
    mic.addEventListener("click", () => (recognition ? recognition.stop() : startDictation()));
  }
  if (synth && speakButton) {
    speakButton.hidden = false;
    speakButton.setAttribute("aria-pressed", String(speakOn));
    speakButton.classList.toggle("chat-on", speakOn);
    speakButton.addEventListener("click", () => {
      speakOn = !speakOn;
      localStorage.setItem("cuisine.chat.speak", speakOn ? "1" : "0");
      speakButton.setAttribute("aria-pressed", String(speakOn));
      speakButton.classList.toggle("chat-on", speakOn);
      if (!speakOn) synth.cancel();
      announce(speakOn ? "Lecture des réponses activée." : "Lecture des réponses désactivée.");
    });
  }

  // Closing the sheet ends the voice mode with it: no mic left running and
  // no voice talking to an empty room.
  dialog.addEventListener("close", () => {
    if (recognition) {
      recognition.abort();
      recognition = null;
      setListening(false);
    }
    synth?.cancel();
  });

  function setListening(on) {
    dialog.classList.toggle("chat-listening", on);
    if (!mic) return;
    mic.setAttribute("aria-pressed", String(on));
    mic.setAttribute("aria-label", on ? "Arrêter la dictée" : "Dicter un message");
    announce(on ? "Dictée en cours, parlez." : "");
  }

  function startDictation() {
    if (busy || !Recognition) return;
    const rec = new Recognition();
    recognition = rec;
    rec.lang = "fr-FR";
    rec.interimResults = true;
    rec.continuous = false;
    rec.onresult = (event) => {
      let interim = "";
      let heard = "";
      for (let i = event.resultIndex; i < event.results.length; i += 1) {
        const result = event.results[i];
        if (result.isFinal) heard += result[0].transcript;
        else interim += result[0].transcript;
      }
      if (heard.trim()) {
        // Voice mode is hands-free: the heard sentence shows in the field,
        // then goes to the coach as if it had been typed.
        input.value = heard.trim();
        autosize();
        rec.stop();
        ask(input.value);
      } else {
        // Interim words appear live, so a misheard word can be seen and the
        // dictée stopped before anything is sent.
        input.value = interim;
        autosize();
        updateSend();
      }
    };
    rec.onerror = (event) => {
      const message = {
        "not-allowed": "Micro refusé : autorisez-le dans les réglages du navigateur.",
        "service-not-allowed": "La dictée est bloquée par le navigateur.",
        "no-speech": "Je n'ai rien entendu. Réessayez.",
        network: "La dictée a besoin du réseau.",
        "audio-capture": "Aucun micro trouvé.",
      }[event.error];
      if (message) toast(message);
      rec.stop();
    };
    rec.onend = () => {
      if (recognition === rec) recognition = null;
      setListening(false);
      updateSend();
    };
    try {
      rec.start();
      setListening(true);
    } catch {
      recognition = null;
      toast("La dictée n'a pas pu démarrer.");
    }
  }

  /** Read a finished answer aloud: its rendered text, without the tool chips. */
  function speakAnswer(node) {
    if (!synth) return;
    synth.cancel();
    const body = node.querySelector(".chat-body")?.cloneNode(true);
    if (!body) return;
    body.querySelector(".chat-tools")?.remove();
    const text = (body.textContent ?? "").replace(/\s+/g, " ").trim();
    if (!text) return;
    const utterance = new SpeechSynthesisUtterance(text);
    utterance.lang = "fr-FR";
    const french = synth.getVoices().find((voice) => voice.lang.toLowerCase().startsWith("fr"));
    if (french) utterance.voice = french;
    synth.speak(utterance);
  }

  /** Ask again as one gesture: drop the failed exchange — from the log and
   * from storage — and resend it. `node` is the answer's element; its previous
   * sibling is the question, found at click time because at render time the
   * nodes may not be inserted yet. */
  function retryExchange(index, node) {
    const convo = conversation;
    const at = day;
    const user = convo.messages[index - 1];
    if (!user || user.role !== "user") return null;
    return () => {
      const asked = node.previousElementSibling;
      node.remove();
      asked?.remove();
      convo.messages.splice(index - 1, 2);
      save(at, convo);
      ask(user.text);
    };
  }

  async function ask(text) {
    text = text.trim();
    if (!text || busy) return;
    // A new question interrupts any answer still being read aloud.
    window.speechSynthesis?.cancel();
    // Captured now: if the calendar day rolls over mid-stream, the answer
    // still belongs to the day it was asked on.
    const convo = conversation;
    const at = day;
    busy = true;
    updateSend();
    input.value = "";
    autosize();
    const user = { role: "user", text };
    const reply = { role: "assistant", text: "", tools: [] };
    convo.messages.push(user, reply);
    const base = convo.messages.length - 2;
    log.querySelector(".chat-welcome")?.remove();
    reset.hidden = false;
    const userNode = renderMessage(user, base, true);
    const replyNode = renderMessage(reply, base + 1, true);
    log.append(userNode, replyNode);
    stick = true;
    scrollToEnd(true);
    const body = replyNode.querySelector(".chat-body");
    const retry = retryExchange(base + 1, replyNode);
    // Busy while streaming, so the live log is read once the answer is whole
    // rather than one fragment at a time.
    log.setAttribute("aria-busy", "true");
    dialog.classList.add("chat-busy");
    // Something visibly thinks from the first instant, before any event arrives.
    renderInto(body, reply, { streaming: true, retry });

    let wrote = false;
    try {
      for await (const event of stream({ message: text, session_id: convo.sessionId, today: at })) {
        if (event.type === "text") {
          reply.text += event.text;
        } else if (event.type === "tool") {
          reply.tools.push({ name: event.name, ok: null });
        } else if (event.type === "tool_result") {
          const pending = reply.tools.findLast((t) => t.name === event.name && t.ok === null);
          if (pending) pending.ok = event.ok;
          if (event.refresh) {
            wrote = true;
            reply.wrote = true;
          }
        } else if (event.type === "done") {
          convo.sessionId = event.session_id;
          if (event.is_error && !reply.error) reply.error = "La réponse s'est interrompue.";
        } else if (event.type === "error") {
          reply.error = event.message;
        }
        renderInto(body, reply, { streaming: true, retry });
        scrollToEnd();
      }
    } catch (error) {
      reply.error = failureText(error);
      renderInto(body, reply, { streaming: true, retry });
    } finally {
      log.setAttribute("aria-busy", "false");
      dialog.classList.remove("chat-busy");
      busy = false;
      updateSend();
      if (!reply.text && !reply.tools.length && !reply.error) {
        reply.error = "Le coach n'a pas répondu.";
      }
      save(at, convo);
      // Re-render the answer whole: caret and thinking dots come down, and an
      // error block gains its retry button. The node may be gone if the day
      // rolled over mid-stream; then there is nothing left to re-render.
      if (replyNode.isConnected) {
        const whole = renderMessage(reply, base + 1);
        replyNode.replaceWith(whole);
        if (speakOn && reply.text && !reply.error) speakAnswer(whole);
      }
      scrollToEnd();
      if (wrote) refresh();
    }
  }

  function renderMessage(message, index, animate = false) {
    const node = el("div", { class: `msg ${message.role}${animate ? " chat-new" : ""}` });
    if (message.role === "user") {
      node.textContent = message.text;
      return node;
    }
    // One identity row per group of coach answers, the way a messaging app
    // marks who is speaking without repeating it on every line.
    const previous = conversation.messages[index - 1];
    if (!previous || previous.role !== "assistant") {
      node.append(el("div", { class: "chat-who" }, icon("coach"), el("span", {}, "Coach")));
    }
    const body = el("div", { class: "chat-body" });
    node.append(body);
    renderInto(body, message, {
      retry: message.error && !message.wrote ? retryExchange(index, node) : null,
    });
    return node;
  }

  function renderInto(body, message, { streaming = false, retry = null } = {}) {
    const tools = message.tools ?? [];
    const parts = [];
    if (tools.length) parts.push(el("div", { class: "chat-tools" }, tools.map(toolChip)));
    if (message.text) parts.push(...markdown(message.text));
    // Before the first word or tool call, something visibly thinks.
    if (streaming && !message.text && !tools.length && !message.error) parts.push(thinking());
    if (message.error) parts.push(errorBlock(message, message.wrote ? null : retry));
    body.replaceChildren(...parts);
    // The caret marks an answer as still arriving; it rides the last block.
    body.classList.toggle("chat-streaming", streaming && Boolean(message.text));
  }

  function toolChip(tool) {
    const state = tool.ok === null ? "pending" : tool.ok ? "done" : "fail";
    return el(
      "span",
      { class: `chip tool-chip chat-tool chat-tool-${state}${tool.ok === false ? " fail" : ""}` },
      // The mark is a shape as well as a colour: pending, done and failed
      // stay distinguishable without colour.
      el("span", { class: "chat-tool-mark", "aria-hidden": "true" },
        state === "done" ? "✓" : state === "fail" ? "✕" : ""),
      TOOL_LABELS[tool.name] ?? tool.name,
      state === "pending" ? el("span", { class: "visually-hidden" }, " (en cours)") : null,
      state === "fail" ? el("span", { class: "visually-hidden" }, " (échec)") : null,
    );
  }

  function thinking() {
    return el(
      "div",
      { class: "chat-thinking" },
      el("span", { class: "chat-dots", "aria-hidden": "true" },
        el("span", {}), el("span", {}), el("span", {})),
      el("span", { class: "visually-hidden" }, "Le coach réfléchit…"),
    );
  }

  function errorBlock(message, retry) {
    return el(
      "div",
      { class: "chat-error" },
      el("p", {}, el("span", { "aria-hidden": "true" }, "⚠️ "), message.error),
      message.wrote
        ? el("p", { class: "chat-error-hint" },
            "Une écriture a peut-être abouti : vérifiez l'écran Jour avant de réessayer.")
        : retry
          ? el("button", { type: "button", class: "chat-retry", onclick: retry }, "Réessayer")
          : null,
    );
  }
}

/** POST /chat and yield each SSE `data:` payload as it arrives. */
async function* stream(body) {
  const response = await fetch("chat", {
    method: "POST",
    headers: { "content-type": "application/json", "x-cuisine": "1" },
    body: JSON.stringify(body),
  });
  if (!response.ok) {
    let message = `HTTP ${response.status}`;
    try {
      message = (await response.json()).error ?? message;
    } catch {
      /* keep the status */
    }
    throw new Error(message);
  }
  if (!response.body) throw new Error("Réponse vide du serveur.");
  const reader = response.body.pipeThrough(new TextDecoderStream()).getReader();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += value;
    let cut;
    while ((cut = buffer.indexOf("\n\n")) !== -1) {
      const chunk = buffer.slice(0, cut);
      buffer = buffer.slice(cut + 2);
      const data = chunk.split("\n").filter((l) => l.startsWith("data: ")).map((l) => l.slice(6)).join("\n");
      if (data) yield JSON.parse(data);
    }
  }
}

// ---- a deliberately small markdown: paragraphs, lists, tables, **bold**, `code` ----

function inline(text) {
  const out = [];
  const pattern = /(\*\*[^*]+\*\*|`[^`]+`)/g;
  let last = 0;
  for (const match of text.matchAll(pattern)) {
    if (match.index > last) out.push(text.slice(last, match.index));
    const token = match[0];
    out.push(token.startsWith("**") ? el("strong", {}, token.slice(2, -2)) : el("code", {}, token.slice(1, -1)));
    last = match.index + token.length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

export function markdown(source) {
  const blocks = [];
  const lines = source.replace(/\r/g, "").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = lines[i];
    if (!line.trim()) {
      i += 1;
      continue;
    }
    if (/^\s*\|.*\|\s*$/.test(line)) {
      const rows = [];
      while (i < lines.length && /^\s*\|.*\|\s*$/.test(lines[i])) rows.push(lines[i++]);
      const cells = (row) => row.trim().slice(1, -1).split("|").map((c) => c.trim());
      const body = rows.filter((row) => !/^\s*\|[\s:|-]+\|\s*$/.test(row)).map(cells);
      const [head, ...rest] = body;
      // A wide table scrolls inside its own box rather than widening the message.
      blocks.push(el("div", { class: "chat-table" }, el("table", {},
        el("thead", {}, el("tr", {}, head.map((c) => el("th", { scope: "col" }, inline(c))))),
        el("tbody", {}, rest.map((r) => el("tr", {}, r.map((c) => el("td", {}, inline(c)))))),
      )));
      continue;
    }
    if (/^\s*([-*•]|\d+[.)])\s+/.test(line)) {
      const ordered = /^\s*\d/.test(line);
      const items = [];
      while (i < lines.length && /^\s*([-*•]|\d+[.)])\s+/.test(lines[i])) {
        items.push(el("li", {}, inline(lines[i].replace(/^\s*([-*•]|\d+[.)])\s+/, ""))));
        i += 1;
      }
      blocks.push(el(ordered ? "ol" : "ul", {}, items));
      continue;
    }
    const heading = line.match(/^#{1,4}\s+(.*)$/);
    if (heading) {
      blocks.push(el("p", {}, el("strong", {}, inline(heading[1]))));
      i += 1;
      continue;
    }
    const para = [];
    while (i < lines.length && lines[i].trim() && !/^\s*(\||[-*•]\s|\d+[.)]\s|#)/.test(lines[i])) para.push(lines[i++]);
    if (!para.length) para.push(lines[i++]);
    blocks.push(el("p", {}, para.flatMap((p, n) => (n ? [el("br"), ...inline(p)] : inline(p)))));
  }
  return blocks;
}
