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

function renderLevel(snap) {
  const level = snap.level;
  $("level-title").textContent = level.title;
  document.title = level.title;
  const briefing = $("briefing");
  briefing.replaceChildren(...level.briefing.map((line) => el("p", null, line)));
  $("goal-text").textContent = level.goal_text;
}

function renderGoal(snap) {
  const goal = snap.goal;
  const pill = $("goal-pill");
  pill.textContent = goal.met ? "Goal: done ✓" : "Goal: not done";
  pill.className = "pill " + (goal.met ? "pill-done" : "pill-todo");
  $("goal-steps").replaceChildren(
    ...goal.steps.map((s) => el("li", s.met ? "met" : "", s.text)),
  );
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
  window.renderMap(snap);
}

// ----- terminal -------------------------------------------------------------

function termWrite(text, className) {
  $("term-out").appendChild(el("div", className, text));
}

function termEcho(line) {
  const row = el("div", "term-echo");
  row.appendChild(el("span", "prompt", PROMPT));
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

function logEntry(line, resp) {
  const fb = resp.feedback;
  const li = el("li", fb.level);
  li.appendChild(el("div", "log-cmd", `${PROMPT} ${line}`));
  li.appendChild(el("div", "log-msg", fb.message));
  if (fb.hint) li.appendChild(el("div", "log-hint", fb.hint));

  if (resp.events.length) {
    const ul = el("ul", "log-events");
    for (const ev of resp.events) {
      const item = el("li");
      item.appendChild(el("span", "ev-kind", ev.kind));
      item.appendChild(document.createTextNode(ev.text));
      if (ev.why) item.appendChild(el("div", "ev-why", ev.why));
      if (ev.trace.length) {
        const details = el("details");
        details.appendChild(el("summary", null, "Why? Show the checks"));
        details.appendChild(traceList(ev.trace));
        item.appendChild(details);
      }
      ul.appendChild(item);
    }
    li.appendChild(ul);
  }
  $("log").prepend(li);
}

function logNote(message, level) {
  const li = el("li", level);
  li.appendChild(el("div", "log-msg", message));
  $("log").prepend(li);
}

// ----- actions --------------------------------------------------------------

async function runCommand(line) {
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

$("reset-btn").addEventListener("click", () => { queue = queue.then(reset); });

queue = queue.then(reset);
