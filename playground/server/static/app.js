// ARP Level 1 page: briefing, goal, terminal and event log.
// All text from the server is inserted with textContent, never as HTML.
"use strict";

const $ = (id) => document.getElementById(id);

const PROMPT = "attacker#";
const history = [];
let historyPos = 0;
let queue = Promise.resolve(); // runs commands and resets one at a time

// ----- tiny DOM helper ------------------------------------------------------

function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined && text !== null) node.textContent = text;
  return node;
}

// ----- server ---------------------------------------------------------------

async function api(method, path, body) {
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers["Content-Type"] = "application/json";
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (res.status === 422) throw new Error("The server could not accept that line (max 200 characters).");
  if (!res.ok) throw new Error(`Server error ${res.status}.`);
  return res.json();
}

// ----- briefing and goal ----------------------------------------------------

// "arp-1" -> "ARP › Level 1"; "ARP Level 1: Man in the middle" -> "Man in the middle".
function levelCrumb(level) {
  const m = /^([a-z]+)-(\d+)$/i.exec(level.id);
  return m ? `${m[1].toUpperCase()} › Level ${m[2]}` : level.title;
}

function levelSubtitle(level) {
  const i = level.title.indexOf(":");
  return i >= 0 ? level.title.slice(i + 1).trim() : "";
}

function renderLevel(snap) {
  const level = snap.level;
  $("crumb").textContent = levelCrumb(level);
  $("level-sub").textContent = levelSubtitle(level);
  document.title = level.title;
  const briefing = $("briefing");
  briefing.replaceChildren(...level.briefing.map((line) => el("p", null, line)));
  $("goal-text").textContent = level.goal_text;
}

function renderGoal(snap) {
  const goal = snap.goal;
  const line = $("goal-line");
  line.textContent = goal.met ? `✓ Goal reached: ${goal.text}` : `Goal: ${goal.text}`;
  line.classList.toggle("met", goal.met);
  $("goal-steps").replaceChildren(
    ...goal.steps.map((s) => el("li", s.met ? "met" : "", s.text)),
  );
  $("replay-btn").hidden = !goal.met;
}

// One line at the bottom of the map describing the state of the network.
function renderStatus(snap) {
  const state = {};
  for (const l of snap.links) state[`${l.a}-${l.b}`] = l.state;
  const toAttacker = state["victim-attacker"];
  let text = "Status: Normal, victim talking to gateway";
  let cls = "state-normal";
  if (toAttacker === "intercepted") {
    text = snap.goal.met
      ? "Status: Goal reached, victim's traffic captured (not forwarded)"
      : "Status: Victim's traffic captured (not forwarded)";
    cls = "state-goal";
  } else if (toAttacker === "poisoned") {
    text = "Status: Victim poisoned, its gateway traffic now comes to you";
    cls = "state-poisoned";
  } else if (snap.defence) {
    text = "Status: Defended, victim's gateway entry is locked";
    cls = "state-defended";
  }
  const status = $("status-line");
  status.textContent = text;
  status.className = "status-line " + cls;
}

// One line above the map saying what the last command changed, or that nothing did.
function renderCaption(resp) {
  const caption = $("map-caption");
  if (!resp) {
    caption.textContent = "Start of level: the victim and the gateway know each other's real MAC.";
    caption.className = "map-caption";
    return;
  }
  const owners = {};
  for (const h of resp.snapshot.hosts) owners[h.mac] = h.name;
  if (resp.changes.length) {
    caption.textContent = "Changed: " + resp.changes
      .map((c) => `${c.host}'s entry for ${c.ip} now → ${c.to} (${owners[c.to] || "nobody"})`)
      .join("; ");
    caption.className = "map-caption caption-changed";
  } else if (resp.events.some((e) => e.kind === "intercepted")) {
    caption.textContent = "The attacker captured a packet. No ARP table changed.";
    caption.className = "map-caption caption-changed";
  } else {
    caption.textContent = "Nothing changed on the network.";
    caption.className = "map-caption caption-none";
  }
}

function render(snap, resp) {
  renderGoal(snap);
  renderCaption(resp || null);
  renderMapState(snap);
}

// The map and its status line, without touching the goal (the replay uses this).
function renderMapState(snap) {
  window.renderMap(snap);
  renderStatus(snap);
}

// ----- terminal -------------------------------------------------------------

function termWrite(text, className) {
  $("term-out").appendChild(el("div", className, text));
}

function termEcho(line, prompt = PROMPT, className = "term-echo") {
  const row = el("div", className);
  row.appendChild(el("span", "prompt", prompt));
  row.appendChild(document.createTextNode(line));
  $("term-out").appendChild(row);
}

function outputClass(line) {
  if (line.startsWith("[sim]")) return "term-sim";
  if (line.startsWith("[teaching view]")) return "term-teach";
  return "";
}

function scrollTerminal() {
  const term = $("term");
  term.scrollTop = term.scrollHeight;
}

// ----- event log ------------------------------------------------------------

function traceList(trace) {
  const ol = el("ol", "trace");
  for (const step of trace) {
    const li = el("li", null, step.check + ": ");
    let value = step.result;
    let cls = "";
    if (value === true) { value = "yes"; cls = "yes"; }
    else if (value === false) { value = "no"; cls = "no"; }
    li.appendChild(el("span", cls, String(value)));
    ol.appendChild(li);
  }
  return ol;
}

// Time since the level started, as T+mm:ss.
let levelStart = Date.now();

function stamp() {
  const s = Math.floor((Date.now() - levelStart) / 1000);
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `T+${mm}:${ss}`;
}

// Oldest first: new lines go at the bottom and the log follows them. The scroll
// position is snapped to the top of a whole line, so the first visible line is
// never cut in half; a little padding at the bottom makes that possible.
function snapLogToEnd() {
  const log = $("log");
  log.style.paddingBottom = "0px";
  const max = log.scrollHeight - log.clientHeight;
  if (max <= 0) return;
  const first = [...log.children].find((li) => li.offsetTop >= max);
  const top = first ? first.offsetTop : max;
  log.style.paddingBottom = `${top - max}px`;
  log.scrollTop = top;
}

function appendLog(li) {
  $("log").appendChild(li);
  snapLogToEnd();
}

// One log line: time, optional tag and command, then the main text. If there are
// details (the "why" and the checks), the line is the summary of a <details>.
function logLine({ level, text, tag, cmd, details, open, cls }) {
  const li = el("li", [level, cls].filter(Boolean).join(" "));
  const line = el(details && details.length ? "summary" : "div", "log-line");
  line.appendChild(el("span", "log-time", stamp()));
  if (tag) line.appendChild(el("span", "ev-kind", tag));
  if (cmd) line.appendChild(el("span", "log-cmd", cmd));
  line.appendChild(el("span", "log-text", text));
  if (details && details.length) {
    const box = el("details");
    box.open = !!open;
    box.appendChild(line);
    const body = el("div", "log-details");
    body.append(...details);
    box.appendChild(body);
    li.appendChild(box);
  } else {
    li.appendChild(line);
  }
  return li;
}

function logEntry(line, resp, replay = false) {
  const fb = resp.feedback;
  const prefix = replay ? "REPLAY " : "";
  appendLog(logLine({
    level: fb.level,
    cls: replay ? "replay" : "",
    cmd: `${prefix}${PROMPT} ${line}`,
    text: fb.message,
    details: fb.hint ? [el("div", "log-hint", fb.hint)] : [],
  }));
  for (const ev of resp.events) {
    const details = [];
    if (ev.why) details.push(el("div", "ev-why", ev.why));
    if (ev.trace.length) details.push(traceList(ev.trace));
    appendLog(logLine({
      level: "event",
      cls: replay ? "replay" : "",
      tag: ev.kind,
      text: ev.text,
      details,
      // In the replay, open the checks behind a rejection: they are the point of it.
      open: replay && ev.kind === "rejected",
    }));
  }
}

function logNote(message, level, detail) {
  appendLog(logLine({ level, text: message, details: detail ? [el("div", null, detail)] : [] }));
}

// ----- actions --------------------------------------------------------------

async function runCommand(line) {
  if (replaying) await backToGame();
  termEcho(line);
  if (line.trim()) {
    history.push(line);
  }
  historyPos = history.length;
  try {
    const resp = await api("POST", "/api/command", { line });
    for (const out of resp.output) termWrite(out, outputClass(out));
    if (resp.status !== "empty") {
      logEntry(line, resp);
      // Packets travel on the old map; the new state is drawn once they land.
      await window.animatePackets(resp.animations);
      render(resp.snapshot, resp);
    }
  } catch (err) {
    termWrite(err.message, "term-dim");
    logNote(err.message, "error");
  }
  scrollTerminal();
}

async function reset() {
  try {
    const { snapshot } = await api("POST", "/api/reset");
    showReplayView(false);
    levelStart = Date.now();
    $("term-out").replaceChildren();
    $("log").replaceChildren();
    $("term-input").value = "";
    history.length = 0;
    historyPos = 0;
    renderLevel(snapshot);
    render(snapshot);
    termWrite("This is a simulation: nothing touches your real network.", "term-dim");
    termWrite("Type help for commands.", "term-dim");
    logNote("New game started. Read the briefing, then use the terminal.", "info");
  } catch (err) {
    termWrite(err.message, "term-dim");
    logNote(err.message, "error");
  }
  $("term-input").focus();
}

// ----- defended replay ------------------------------------------------------
// Re-runs the winning commands against a network where the victim has a static
// ARP entry for the gateway. The live game on the server is not changed.

const REPLAY_PROMPT = "[replay] attacker#";
const FRAME_PAUSE_MS = 600;
let replaying = false;

function showReplayView(on, text) {
  replaying = on;
  $("replay-banner").hidden = !on;
  $("replay-text").textContent = text || "";
  document.querySelector(".map-panel").classList.toggle("replaying", on);
  $("replay-btn").disabled = on;
}

async function replay() {
  let data;
  try {
    data = await api("POST", "/api/replay");
  } catch (err) {
    logNote(err.message, "error");
    return;
  }
  const whose = data.source === "yours" ? "your winning commands" : "the recorded solution";
  showReplayView(true, `The victim now has a locked entry for the gateway. Re-running ${whose}…`);
  termWrite("--- replay with a static ARP entry (your game is unchanged) ---", "term-replay");
  logNote(`Replay started: ${whose} against the defended network.`, "info");

  renderMapState(data.start);
  $("map-caption").textContent = "Replay start: the victim's entry for the gateway is locked.";
  $("map-caption").className = "map-caption caption-changed";
  await wait(FRAME_PAUSE_MS);

  for (const frame of data.frames) {
    termEcho(frame.line, REPLAY_PROMPT, "term-replay");
    for (const out of frame.output) termWrite(out, outputClass(out));
    scrollTerminal();
    logEntry(frame.line, frame, true);
    await window.animatePackets(frame.animations);
    renderMapState(frame.snapshot);
    renderCaption(frame);
    await wait(FRAME_PAUSE_MS);
  }

  termWrite("--- end of replay ---", "term-replay");
  scrollTerminal();
  logNote(data.goal_met ? "The defence did not stop the attack." : "Why the attack failed", "summary", data.summary);
  $("replay-text").textContent = data.summary;
}

async function backToGame() {
  try {
    const { snapshot } = await api("GET", "/api/state");
    showReplayView(false);
    render(snapshot);
    $("map-caption").textContent = "Back to your game.";
    termWrite("--- back to your game ---", "term-replay");
  } catch (err) {
    logNote(err.message, "error");
  }
}

function wait(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

// ----- theme ----------------------------------------------------------------
// The <head> script has already set data-theme; this keeps the button in step and saves changes.

function currentTheme() {
  return document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark";
}

// The button names the mode it switches to.
function showTheme() {
  const target = currentTheme() === "light" ? "dark" : "light";
  const label = target === "light" ? "Light mode" : "Dark mode";
  $("theme-label").textContent = label;
  $("theme-btn").setAttribute("aria-label", `Switch to ${target} mode`);
  $("theme-btn").title = `Switch to ${target} mode`;
}

// Pause the background animation while the tab is hidden.
document.addEventListener("visibilitychange", () => {
  document.documentElement.classList.toggle("paused", document.hidden);
});

function toggleTheme() {
  const next = currentTheme() === "light" ? "dark" : "light";
  document.documentElement.setAttribute("data-theme", next);
  try { localStorage.setItem("theme", next); } catch (e) { /* storage blocked: theme lasts this page only */ }
  showTheme();
}

// ----- wiring ---------------------------------------------------------------

// Lines typed while an earlier one is still running wait their turn, in order.
$("term-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const input = $("term-input");
  const line = input.value;
  input.value = "";
  queue = queue.then(() => runCommand(line));
});

$("term-input").addEventListener("keydown", (event) => {
  const input = event.target;
  if (event.key === "ArrowUp" && historyPos > 0) {
    historyPos -= 1;
    input.value = history[historyPos];
    event.preventDefault();
  } else if (event.key === "ArrowDown" && historyPos < history.length) {
    historyPos += 1;
    input.value = history[historyPos] || "";
    event.preventDefault();
  }
});

$("term").addEventListener("click", () => {
  if (!window.getSelection().toString()) $("term-input").focus();
});

$("theme-btn").addEventListener("click", toggleTheme);
showTheme();

// Briefing drawer: open on load for now (remembering its state comes in a later step).
function setBriefing(open) {
  $("briefing-drawer").classList.toggle("closed", !open);
  $("briefing-btn").setAttribute("aria-expanded", String(open));
}
$("briefing-btn").addEventListener("click", () => {
  setBriefing($("briefing-btn").getAttribute("aria-expanded") !== "true");
});
$("briefing-close").addEventListener("click", () => {
  setBriefing(false);
  $("briefing-btn").focus();
});
setBriefing(true);

$("reset-btn").addEventListener("click", () => { queue = queue.then(reset); });
$("replay-btn").addEventListener("click", () => { queue = queue.then(replay); });
$("replay-back").addEventListener("click", () => { queue = queue.then(backToGame); });

queue = queue.then(reset);
