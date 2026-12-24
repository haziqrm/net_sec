// The level screen (#/arp/1): top bar, map, terminal and event log.
//
// Order of events for each command (kept from the original page):
//   1. the terminal output, the log lines and the coach card appear together,
//   2. the packets travel across the map, which still shows the OLD state,
//   3. only then is the new snapshot committed to state and drawn,
// so an ARP card changes at the moment its packet lands. All actions (commands,
// reset, walkthrough steps) run one at a time through the action queue.
//
// The defended replay and the worked example share one walkthrough player: the
// server sends a start snapshot and one frame per command, and the player steps
// through them (Back, Next, Play, Exit). While it runs the terminal is read-only and
// the live game is not touched. The replay shows every address and plays at the
// normal pace. The worked example starts hidden like a new game and goes slowly: each
// step shows its banner, types the command, prints the output a line at a time, moves
// the packets at half speed and then holds, with a speed control (Slow, Normal,
// Step-by-step). With reduced motion it does not type or pulse and waits for Next.
//
// On a first visit a scenario card comes before the level, and from it an optional tour
// of the interface (tour/). Leaving either resets the level, so the log clock and the
// terminal start clean.
import { useCallback, useEffect, useRef, useState } from "react";
import { getHint, getReplay, getState, noteTour, resetGame, sendCommand } from "../api.js";
import { outputClass, stamp } from "../format.js";
import { useActionQueue } from "../hooks/useActionQueue.js";
import { useTheme } from "../hooks/useTheme.js";
import TopBar from "../components/TopBar.jsx";
import Drawer from "../components/Drawer.jsx";
import MapPanel from "../components/MapPanel.jsx";
import Terminal, { PROMPT } from "../components/Terminal.jsx";
import EventLog from "../components/EventLog.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import IntroCard from "../components/IntroCard.jsx";
import { introWanted, markIntroSeen, takeTourRequest, tourOffered } from "../tour/firstRun.js";
import { markCompleted } from "../progress.js";
import { exampleSpeed, reducedMotion } from "../prefs.js";
import Tour from "../tour/Tour.jsx";
import { INTERFACE_TOUR, readOnly, stepsFor } from "../tour/steps.js";
import NetworkMap from "../map/NetworkMap.jsx";
import HostTip from "../map/HostTip.jsx";

const FRAME_PAUSE_MS = 600;
const REVEAL_MS = 800; // worked example: time between hosts appearing after arp-scan
/** How each walkthrough looks: log tag and class, terminal prompt. */
const WALK = {
  defended: { tag: "REPLAY", cls: "replay", prompt: "[replay] attacker#" },
  example: { tag: "EXAMPLE", cls: "example", prompt: "[example] attacker#" },
};

// Worked-example pacing, in ms: hold the banner before typing, per typed character,
// pause after typing, per output line, packet speed (0.5 is half speed), and how long
// the result stays before the next step plays. Step-by-step uses the slow pace inside
// a step but never moves on by itself.
const PACE = {
  slow: { hold: 1500, type: 40, pause: 1000, line: 250, speed: 0.5, after: 2500 },
  normal: { hold: 500, type: 12, pause: 300, line: 80, speed: 1, after: 1200 },
};
PACE.step = PACE.slow;
// Reduced motion: no typing, the output at once, packets as still marks.
const STILL_PACE = { hold: 0, type: 0, pause: 0, line: 0, speed: 1, after: 2500 };
// (Settings can override the system's setting; prefs.js resolves it.)

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
/** Waits ``ms``, in short slices, giving up early once ``alive()`` turns false. */
const sleep = async (ms, alive) => {
  const end = Date.now() + ms;
  while (alive() && Date.now() < end) await wait(Math.min(100, end - Date.now()));
  return alive();
};

/**
 * @param {{levelId: string, route: import("../hooks/useRoute.js").Route,
 *          guard: {current: ?((to: string) => boolean)}, arrived?: boolean}} props
 *   the level to play (such as "arp-1"), its route for the breadcrumb, the shell's
 *   leave guard, which this screen sets while a game is under way, and whether it was
 *   reached from another screen (then focus stays on the heading, not the terminal)
 */
export default function LevelScreen({ levelId, route, guard, arrived = false }) {
  const { theme, toggle: toggleTheme } = useTheme();
  const enqueue = useActionQueue();

  const [level, setLevel] = useState(null);
  const [gameSnap, setGameSnap] = useState(null); // drives the goal bar and drawer
  // Leaving asks first while the game is under way: commands typed, goal not met.
  const goalMet = useRef(false);
  goalMet.current = !!(gameSnap && gameSnap.goal.met);
  useEffect(() => {
    guard.current = () => history.current.length > 0 && !goalMet.current;
    return () => { guard.current = null; };
  }, [guard]);
  // A won game is remembered for this session (level selection shows a tick).
  const won = !!(gameSnap && gameSnap.goal.met);
  useEffect(() => { if (won) markCompleted(levelId); }, [won, levelId]);
  // What the map draws: a snapshot, what may be shown of it, and hosts to highlight.
  const [mapView, setMapView] = useState({ snap: null, reveal: null, spot: null });
  const [termLines, setTermLines] = useState([]);
  const [scrollTick, setScrollTick] = useState(0);
  const [log, setLog] = useState([]);
  // The walkthrough player, or null: {mode, intro, text, index, total, playing, busy, done}.
  const [walk, setWalk] = useState(null);
  const [briefingOpen, setBriefingOpen] = useState(false); // the Briefing button opens it
  // The introduction: "card" (the scenario card), "tour" or null (playing).
  // "card" (the scenario card), "tour", "asked" (Settings asked for the tour: it starts
  // once the level is loaded) or null. The automatic tour is interactive and starts the
  // level afresh at the end; the "?" button's and the briefing's tour is read-only.
  const [intro, setIntro] = useState(() => (takeTourRequest() ? "asked" : introWanted(levelId) ? "card" : null));
  const [offerTour] = useState(tourOffered); // decided before this level is marked seen
  const tourKind = useRef(/** @type {{readOnly: boolean, briefing: boolean, returnTo: string}} */ (null));
  const [tourSteps, setTourSteps] = useState([]);
  // The last command that finished, numbered, so the tour can tell when one has run.
  const [lastCommand, setLastCommand] = useState(null);
  const [tip, setTip] = useState({ host: null, via: null }); // host details tooltip
  const [coach, setCoach] = useState(null); // the coach slot under the terminal
  const [confirmExample, setConfirmExample] = useState(false); // the worked-example dialog
  const [confirmDefence, setConfirmDefence] = useState(false); // the defence-switch dialog

  // Whether the live game runs with the defence on. Reset keeps it; the switch flips it.
  const defence = useRef(false);

  const nextId = useRef(0);
  const levelStart = useRef(Date.now());
  const history = useRef([]);
  const historyPos = useRef(0);
  const replaying = useRef(false); // a walkthrough is on screen
  const walkData = useRef(null); // the server's ReplayResponse
  const walkMode = useRef(null);
  const walkIndex = useRef(-1); // last frame drawn; -1 is the start snapshot
  const walkSeen = useRef(-1); // furthest frame reached
  const walkPlaying = useRef(false);
  const walkSpeed = useRef("slow"); // worked example: "slow", "normal" or "step"
  const walkGen = useRef(0); // bumped on exit or reset, so a step in progress stops
  const inputRef = useRef(null);
  const map = useRef(null); // imperative handle: map.current.animate(animations)

  // What the student has found out in this game. The map hides the attacker's own
  // address until ip addr works, and the other hosts' addresses until arp-scan does.
  const discovered = useRef({ self: false, scan: false });

  // Hints: for each goal step, the hint cards opened so far. The server sends each one
  // only when it is asked for. A reset puts a new list here.
  const hintsShown = useRef([]);
  const hintLoading = useRef(false);

  // ----- terminal and log helpers (append only) ---------------------------------
  const id = () => ++nextId.current;
  // `walk` marks terminal lines and log entries that belong to a walkthrough frame, so
  // Back can take them away again (and leaving the worked example removes them all).
  const termWrite = (text, cls = "", walk = undefined) => setTermLines((ls) => [...ls, { id: id(), text, cls, walk }]);
  const termEcho = (text, prompt = PROMPT, cls = "term-echo", walk = undefined, typing = false) => {
    const lineId = id();
    setTermLines((ls) => [...ls, { id: lineId, echo: true, prompt, text, cls, walk, typing }]);
    return lineId;
  };
  /** Change a line's text (the worked example types its commands out). */
  const termSet = (lineId, text, typing) =>
    setTermLines((ls) => ls.map((l) => (l.id === lineId ? { ...l, text, typing } : l)));
  const scrollTerminal = () => setScrollTick((t) => t + 1);
  const addLog = (entry) => setLog((ls) => [...ls, { id: id(), time: stamp(levelStart.current), ...entry }]);

  /** @param {?{tag: string, cls: string}} w  the walkthrough, or null for the live game */
  const logEntry = (line, resp, w = null, walk = undefined) => {
    const fb = resp.feedback;
    const cls = w ? w.cls : "";
    addLog({
      level: fb.level, cls, walk, cmd: `${w ? w.tag + " " : ""}${PROMPT} ${line}`, text: fb.message,
      details: fb.hint ? { hint: fb.hint } : undefined,
    });
    for (const ev of resp.events) {
      addLog({
        level: "event", cls, walk, tag: ev.kind, text: ev.text,
        details: { why: ev.why, trace: ev.trace },
        // In the replay, open the checks behind a rejection: they are the point of it.
        open: !!w && ev.kind === "rejected",
      });
    }
  };
  const logNote = (text, level, note, extra = {}) =>
    addLog({ level, text, details: note ? { note } : undefined, ...extra });

  const animate = async (animations, opts) => {
    if (map.current) await map.current.animate(animations, opts);
  };

  // The goal bar and the map, from the live game.
  const render = (snap) => {
    setGameSnap(snap);
    setMapView({ snap, reveal: { ...discovered.current }, spot: null });
  };

  // ----- actions -------------------------------------------------------------------

  const runCommand = async (line) => {
    if (replaying.current) return; // the terminal is read-only during a walkthrough
    termEcho(line);
    if (line.trim()) history.current.push(line);
    historyPos.current = history.current.length;
    try {
      const resp = await sendCommand(line);
      for (const out of resp.output) termWrite(out, outputClass(out));
      if (resp.status !== "empty") {
        // The log line and the coach card say the same thing, so they change together,
        // before the packets move. An open hint stays while its step is still to do;
        // the feedback is in the log anyway.
        logEntry(line, resp);
        const feedback = { kind: "feedback", level: resp.feedback.level, text: resp.feedback.message, detail: resp.feedback.hint };
        const steps = resp.snapshot.goal.steps;
        setCoach((c) => (c && c.kind === "hint" && !steps[c.step].met ? c : feedback));
        scrollTerminal(); // the output is in; show it while the packets travel
        // Packets travel on the old map; the new state is drawn once they land.
        await animate(resp.animations);
        if (resp.status === "ok") {
          const name = line.trim().split(/\s+/)[0];
          if (name === "ip") discovered.current.self = true;
          if (name === "arp-scan") discovered.current.scan = true;
        }
        render(resp.snapshot);
      }
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
      setCoach({ kind: "feedback", level: "error", text: err.message });
    }
    scrollTerminal();
  };

  /** ``reason`` tells the server's log why: "open", "begin" (the introduction ended) or "restart". */
  const reset = async (withDefence = defence.current, focusTerminal = true, reason = "restart") => {
    try {
      const { snapshot } = await resetGame(withDefence, levelId, reason);
      defence.current = snapshot.defence;
      clearWalk();
      setCoach(null);
      levelStart.current = Date.now();
      setTermLines([]);
      setLog([]);
      if (inputRef.current) inputRef.current.value = "";
      history.current = [];
      historyPos.current = 0;
      discovered.current = { self: false, scan: false };
      hintsShown.current = [];
      setLevel(snapshot.level);
      render(snapshot);
      termWrite("This is a simulation: nothing touches your real network.", "term-dim");
      termWrite("Type help for commands.", "term-dim");
      logNote("New game started. Read the briefing, then use the terminal.", "info");
      if (snapshot.defence) {
        const lock = snapshot.level.defence_locks;
        logNote("The defence is on" + (lock ? `: the ${lock.host} has a locked (static) ARP entry for the ${lock.of}.` : "."), "info");
      }
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
    }
    if (focusTerminal && inputRef.current) inputRef.current.focus();
  };

  // ----- the walkthrough player (defended replay and worked example) -------------

  const clearWalk = () => {
    walkPlaying.current = false;
    walkData.current = null;
    walkMode.current = null;
    replaying.current = false;
    setWalk(null);
  };

  /**
   * The coach card for worked-example frame `i`: what the parts of the typed command
   * mean, and once it has run, the ARP change (before and after) and what you now
   * know. null when the step has none of these (the banner carries the caption).
   */
  const captionCard = (i, done = false) => {
    const data = walkData.current;
    if (i < 0) return null;
    const frame = data.frames[i];
    const notes = frame.notes || [];
    const change = done && frame.changes && frame.changes.length ? frame.changes[0] : undefined;
    const detail = done && frame.result ? frame.result : undefined;
    if (!notes.length && !change && !detail) return null;
    return { kind: "caption", step: i + 1, total: data.frames.length, text: "", notes, change, detail };
  };

  /** The banner's title and text at frame `i` of the worked example. */
  const walkInfo = (i) => {
    const data = walkData.current;
    if (i < 0) {
      return { title: "Worked example",
               text: "The full solution, on a separate copy of the network. Your own game is unchanged. "
                 + "Press Play to watch it, or Next to go one step at a time." };
    }
    return { title: data.frames[i].title, text: data.frames[i].caption };
  };

  // The worked example starts hidden, like a new game, and its own frames reveal the
  // addresses: ip addr your own, arp-scan the others. The replay shows everything.
  const walkReveal = (i) => {
    if (walkMode.current !== "example") return null;
    const r = { self: false, scan: false };
    for (const f of walkData.current.frames.slice(0, i + 1)) {
      if (f.status !== "ok") continue;
      const name = f.line.trim().split(/\s+/)[0];
      if (name === "ip") r.self = true;
      if (name === "arp-scan") r.scan = true;
    }
    return r;
  };

  /** Hosts in the order arp-scan printed them (gateway first, then the victim). */
  const scanOrder = (frame) => {
    const byIp = Object.fromEntries(frame.snapshot.hosts.map((h) => [h.ip, h.name]));
    return frame.output.map((l) => byIp[l.trim().split(/\s+/)[0]]).filter((n) => n && n !== frame.snapshot.player);
  };

  // Fetch the frames and show the start. The defended replay then plays itself; the
  // worked example waits for Next or Auto-play.
  const startWalk = async (mode) => {
    let data;
    try {
      data = await getReplay(mode);
    } catch (err) {
      logNote(err.message, "error");
      return;
    }
    const w = WALK[mode];
    walkData.current = data;
    walkMode.current = mode;
    walkIndex.current = -1;
    walkSeen.current = -1;
    walkGen.current += 1;
    walkSpeed.current = reducedMotion() ? "step" : exampleSpeed();
    replaying.current = true;
    let intro, header, note;
    if (mode === "defended") {
      const whose = data.source === "yours" ? "your winning commands" : "the recorded solution";
      const lock = data.start.level.defence_locks;
      intro = (lock ? `The ${lock.host} now has a locked entry for the ${lock.of}. ` : "") + `Re-running ${whose}…`;
      header = "--- replay with a static ARP entry (your game is unchanged) ---";
      note = `Replay started: ${whose} against the defended network.`;
    } else {
      intro = walkInfo(-1).text;
      header = "--- worked example (your game is unchanged) ---";
      note = "Worked example started.";
    }
    setWalk({ mode, intro, text: intro, title: mode === "example" ? walkInfo(-1).title : "", index: -1,
              total: data.frames.length, playing: false, done: false, speed: walkSpeed.current });
    setCoach(null);
    termWrite(header, "term-replay", -1);
    scrollTerminal();
    logNote(note, "info", undefined, { cls: w.cls, walk: -1 });
    setMapView({ snap: data.start, reveal: walkReveal(-1), spot: null });
    if (mode === "defended") {
      await wait(FRAME_PAUSE_MS);
      await autoPlay();
    }
  };

  // Run the next frame: type it out, log it, move the packets, then draw it.
  const stepForward = async () => {
    const data = walkData.current;
    const mode = walkMode.current;
    if (!data) return;
    const i = walkIndex.current + 1;
    if (i >= data.frames.length) return;
    const w = WALK[mode];
    const frame = data.frames[i];
    const last = i === data.frames.length - 1;
    const gen = walkGen.current;
    const alive = () => walkGen.current === gen && walkData.current === data; // not left or reset
    walkIndex.current = i;
    walkSeen.current = Math.max(walkSeen.current, i);
    setWalk((s) => s && { ...s, index: i, busy: true }); // Back and Next wait for the step
    if (mode === "example") {
      // The banner and the spotlight first, then the command typed out, then the
      // output a line at a time, then the packets at the chosen speed.
      const pace = reducedMotion() ? STILL_PACE : PACE[walkSpeed.current];
      const info = walkInfo(i);
      setWalk((s) => s && { ...s, title: info.title, text: info.text });
      setCoach(null);
      setMapView((v) => ({ ...v, spot: frame.spot && frame.spot.length ? frame.spot : null }));
      if (!(await sleep(pace.hold, alive))) return;
      if (pace.type) {
        const lineId = termEcho("", w.prompt, "term-replay", i, true);
        scrollTerminal();
        for (let k = 1; k <= frame.line.length; k++) {
          termSet(lineId, frame.line.slice(0, k), k < frame.line.length);
          await wait(pace.type);
          if (!alive()) return;
        }
      } else {
        termEcho(frame.line, w.prompt, "term-replay", i);
      }
      scrollTerminal();
      setCoach(captionCard(i)); // what the parts of the command mean, if the step says
      if (!(await sleep(pace.pause, alive))) return;
      for (const out of frame.output) {
        termWrite(out, outputClass(out), i);
        scrollTerminal();
        if (pace.line && !(await sleep(pace.line, alive))) return;
      }
      logEntry(frame.line, frame, w, i);
      await animate(frame.animations, { speed: pace.speed, label: frame.packet_label || undefined });
    } else {
      termEcho(frame.line, w.prompt, "term-replay", i);
      for (const out of frame.output) termWrite(out, outputClass(out), i);
      scrollTerminal();
      logEntry(frame.line, frame, w, i);
      await animate(frame.animations);
    }
    if (!alive()) return; // reset or exit while the packets moved
    const before = walkReveal(i - 1);
    const after = walkReveal(i);
    if (after && after.scan && !before.scan) {
      // arp-scan: the hosts appear one at a time, each highlighted as it does.
      const shown = [];
      for (const name of scanOrder(frame)) {
        shown.push(name);
        setMapView({ snap: frame.snapshot, reveal: { ...after, scan: [...shown] }, spot: [name] });
        await wait(REVEAL_MS);
        if (walkData.current !== data) return;
      }
    }
    const spot = mode === "example" && frame.spot && frame.spot.length ? frame.spot : null;
    setMapView({ snap: frame.snapshot, reveal: after, spot });
    if (mode === "example") setCoach(captionCard(i, true));
    setWalk((s) => s && { ...s, busy: false });
    if (last) {
      termWrite(mode === "defended" ? "--- end of replay ---" : "--- end of worked example ---", "term-replay", i);
      scrollTerminal();
      if (mode === "defended") {
        logNote(data.goal_met ? "The defence did not stop the attack." : "Why the attack failed", "summary",
                data.summary, { cls: w.cls, walk: i });
      } else {
        logNote("Worked example complete", "summary", data.summary, { cls: w.cls, walk: i });
      }
      setWalk((s) => s && { ...s, done: true, text: data.summary });
    }
  };

  // Go back one frame: redraw it without animation and take away the later lines.
  const stepBack = () => {
    const data = walkData.current;
    if (!data || walkIndex.current < 0) return;
    const i = walkIndex.current - 1;
    walkIndex.current = i;
    setTermLines((ls) => ls.filter((l) => l.walk === undefined || l.walk <= i));
    setLog((ls) => ls.filter((e) => e.walk === undefined || e.walk <= i));
    const example = walkMode.current === "example";
    const spot = example && i >= 0 && data.frames[i].spot.length ? data.frames[i].spot : null;
    setMapView({ snap: i < 0 ? data.start : data.frames[i].snapshot, reveal: walkReveal(i), spot });
    if (example) {
      const info = walkInfo(i);
      setWalk((s) => s && { ...s, index: i, done: false, title: info.title, text: info.text });
      setCoach(captionCard(i, true));
    } else {
      setWalk((s) => s && { ...s, index: i, done: false, text: s.intro });
    }
    scrollTerminal();
  };

  // Next, with a pause between frames, until the end or until Pause is pressed.
  const autoPlay = async () => {
    const data = walkData.current;
    if (!data) return;
    const example = walkMode.current === "example";
    if (example && walkSpeed.current === "step") return; // step-by-step: Next only
    const gen = walkGen.current;
    const playing = () => walkPlaying.current && walkGen.current === gen && walkData.current === data
      && !(example && walkSpeed.current === "step");
    walkPlaying.current = true;
    setWalk((s) => s && { ...s, playing: true });
    while (playing() && walkIndex.current < data.frames.length - 1) {
      await stepForward();
      if (walkIndex.current >= data.frames.length - 1) break;
      const pause = !example ? FRAME_PAUSE_MS : reducedMotion() ? STILL_PACE.after : PACE[walkSpeed.current].after;
      await sleep(pause, playing);
    }
    walkPlaying.current = false;
    setWalk((s) => s && { ...s, playing: false });
  };

  // Back to the live game. Leaving the worked example also takes its lines out of the
  // terminal and the log (they hold addresses the student may not have found yet).
  const exitWalk = async () => {
    const data = walkData.current;
    const mode = walkMode.current;
    if (!data) return;
    const seen = walkSeen.current + 1;
    const total = data.frames.length;
    clearWalk();
    setCoach(null);
    if (mode === "example") {
      setTermLines((ls) => ls.filter((l) => l.walk === undefined));
      setLog((ls) => ls.filter((e) => e.walk === undefined));
      logNote(`Worked example viewed (${seen === total ? `${total} steps` : `${seen} of ${total} steps`})`, "info");
    } else {
      termWrite("--- back to your game ---", "term-replay");
    }
    scrollTerminal();
    try {
      const { snapshot } = await getState();
      render(snapshot);
    } catch (err) {
      logNote(err.message, "error");
    }
    if (inputRef.current) inputRef.current.focus();
  };

  // ----- hints -------------------------------------------------------------------
  // Hint opens the first unmet goal step at the hint the student last reached (the first
  // one to begin with). Next hint goes one further. Each hint is fetched, and recorded by
  // the server, once.

  const fetchHint = async (step) => {
    if (hintLoading.current) return;
    hintLoading.current = true;
    const opened = hintsShown.current;
    try {
      const h = await getHint(step + 1);
      if (hintsShown.current !== opened) return; // the level was reset meanwhile
      const card = { kind: "hint", step, hint: h.level, total: h.total, text: h.text };
      opened[step] = [...(opened[step] || []), card];
      addLog({ level: "info", text: `Hint used (step ${step + 1}, level ${h.level})` });
      setCoach(card);
    } catch (err) {
      logNote(err.message, "error");
    } finally {
      hintLoading.current = false;
    }
  };

  const openHint = () => {
    if (!level || !gameSnap || gameSnap.goal.met || replaying.current) return;
    const step = gameSnap.goal.steps.findIndex((s) => !s.met);
    if (step < 0 || !level.hint_counts[step]) return;
    const opened = hintsShown.current[step];
    if (opened) setCoach(opened[opened.length - 1]);
    else fetchHint(step);
  };

  const nextHint = () => {
    if (!coach || coach.kind !== "hint" || coach.hint >= coach.total) return;
    fetchHint(coach.step);
  };

  // ----- wiring --------------------------------------------------------------------

  // Start a fresh game once on load (the guard keeps React's dev double-run to one reset).
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    enqueue(() => reset(defence.current, !arrived, "open"));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (level) document.title = `${level.title} · Network Security Playground`;
  }, [level]);

  const onSubmit = (line) => enqueue(async () => {
    await runCommand(line);
    setLastCommand((c) => ({ line, n: (c ? c.n : 0) + 1 }));
  });
  // Pause stops auto-play at once; the other buttons stop it, then wait their turn.
  const stopPlaying = () => { walkPlaying.current = false; };
  // Leaving or resetting stops a step in progress at once (it checks walkGen).
  const stopWalk = () => { stopPlaying(); walkGen.current += 1; };
  const walkControls = {
    onBack: () => { stopPlaying(); enqueue(stepBack); },
    onNext: () => { stopPlaying(); enqueue(stepForward); },
    onAuto: () => (walkPlaying.current ? stopPlaying() : enqueue(autoPlay)),
    onExit: () => { stopWalk(); enqueue(exitWalk); },
    onTry: () => { stopWalk(); enqueue(exitWalk); enqueue(reset); },
    onSpeed: (speed) => {
      walkSpeed.current = speed;
      if (speed === "step") stopPlaying();
      setWalk((s) => s && { ...s, speed });
    },
  };
  const askExample = () => { if (!replaying.current) setConfirmExample(true); };
  const askDefence = () => { if (!replaying.current) setConfirmDefence(true); };
  const switchDefence = () => {
    setConfirmDefence(false);
    enqueue(() => reset(!defence.current));
  };
  const defenceOn = !!(gameSnap && gameSnap.defence);
  const lock = (level && level.defence_locks) || { host: "victim", of: "gateway" };
  const startExample = () => {
    setConfirmExample(false);
    enqueue(() => startWalk("example"));
  };
  const onHistory = (dir) => {
    const h = history.current;
    if (dir < 0 && historyPos.current > 0) {
      historyPos.current -= 1;
      return h[historyPos.current];
    }
    if (dir > 0 && historyPos.current < h.length) {
      historyPos.current += 1;
      return h[historyPos.current] || "";
    }
    return null;
  };

  // The tour starts with the briefing closed, so the map is where the tour expects it.
  // ``returnTo`` (read-only tour only) is the control that gets focus back at the end.
  const startTour = (returnTo = null) => {
    if (!level || walk) return;
    tourKind.current = { readOnly: !!returnTo, briefing: briefingOpen, returnTo };
    setBriefingOpen(false);
    const steps = stepsFor(INTERFACE_TOUR, level.tour_notes);
    setTourSteps(returnTo ? readOnly(steps) : steps);
    setIntro("tour");
  };
  useEffect(() => {
    if (intro === "asked" && level && gameSnap) startTour();
  }, [intro, level, gameSnap]); // eslint-disable-line react-hooks/exhaustive-deps
  // The tour also reports its steps and how it ended; only its opening is recorded.
  const tourEvent = useCallback((e) => { if (e.type === "tour_started") noteTour(); }, []);

  // Leaving the introduction starts the level afresh (the clock restarts at T+00:00).
  // The read-only tour changes nothing: the briefing is as it was, focus goes back.
  const endIntro = () => {
    const kind = tourKind.current;
    tourKind.current = null;
    setIntro(null);
    if (kind && kind.readOnly) {
      setBriefingOpen(kind.briefing);
      // (the briefing may still be opening: try again for a moment until focus lands)
      let tries = 0;
      const back = () => {
        const el = document.getElementById(kind.returnTo);
        el?.focus();
        if (document.activeElement !== el && ++tries < 30) setTimeout(back, 20);
      };
      requestAnimationFrame(back);
      return;
    }
    markIntroSeen(levelId);
    enqueue(() => reset(defence.current, true, "begin"));
  };

  const closeBriefing = useCallback(() => {
    setBriefingOpen(false);
    document.getElementById("briefing-btn")?.focus();
  }, []);

  return (
    <>
      <TopBar
        route={route}
        level={level}
        goal={gameSnap && gameSnap.goal}
        briefingOpen={briefingOpen}
        onBriefing={() => setBriefingOpen((o) => !o)}
        replaying={!!walk}
        onReplay={() => enqueue(() => startWalk("defended"))}
        theme={theme}
        onTheme={toggleTheme}
        onHelp={() => startTour("help-btn")}
        helpDisabled={!level || !!walk || intro !== null}
      />
      <main className="stage">
        <MapPanel
          defence={defenceOn}
          onDefence={askDefence}
          snap={mapView.snap}
          walk={walk}
          {...walkControls}
          briefingOpen={briefingOpen}
          drawer={<Drawer open={briefingOpen} level={level} goal={gameSnap && gameSnap.goal} onClose={closeBriefing}
            onTour={() => startTour("tour-again")} tourDisabled={!level || !!walk} />}
        >
          <NetworkMap ref={map} snap={mapView.snap} reveal={mapView.reveal} tipHost={tip.host} spot={mapView.spot} />
          <HostTip snap={mapView.snap} reveal={mapView.reveal} tip={tip} setTip={setTip} />
        </MapPanel>
        <Terminal
          lines={termLines}
          scrollTick={scrollTick}
          inputRef={inputRef}
          onSubmit={onSubmit}
          onHistory={onHistory}
          onReset={() => { stopWalk(); enqueue(reset); }}
          readOnly={walk ? walk.mode : null}
          coach={coach}
          onDismissCoach={() => setCoach(null)}
          onHint={openHint}
          onNextHint={nextHint}
          hintDisabled={!gameSnap || gameSnap.goal.met || !!walk}
          onExample={level && !level.has_example ? null : askExample}
          exampleDisabled={!level || !!walk}
        />
        <EventLog entries={log} />
      </main>
      <ConfirmDialog
        id="example"
        open={confirmExample}
        title="Show the worked example?"
        text="This shows the full solution. Your own game stays as it is."
        confirmLabel="Show worked example"
        onConfirm={startExample}
        onClose={() => setConfirmExample(false)}
      />
      <ConfirmDialog
        id="defence"
        open={confirmDefence}
        title={defenceOn ? "Turn the defence off?" : "Turn the defence on?"}
        text={defenceOn
          ? "This restarts the level without the static ARP entry, so the " + lock.host + " believes forged replies again. Your progress in this game is lost."
          : `This restarts the level with a static (locked) ARP entry for the ${lock.of} on the ${lock.host}, so it rejects forged replies. Your progress in this game is lost.`}
        confirmLabel={defenceOn ? "Restart with defence off" : "Restart with defence on"}
        onConfirm={switchDefence}
        onClose={() => setConfirmDefence(false)}
      />
      <IntroCard open={intro === "card" && !!level} level={level} snap={gameSnap} offerTour={offerTour} onTour={() => startTour()} onSkip={endIntro} />
      {intro === "tour" && tourSteps.length > 0 && (
        <Tour steps={tourSteps} lastCommand={lastCommand} tipHost={tip.host} onEnd={endIntro} onEvent={tourEvent}
          doneLabel={tourKind.current && tourKind.current.readOnly ? "Done" : "Start level"} />
      )}
    </>
  );
}
