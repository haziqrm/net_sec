// The level screen (#/arp/1): top bar, map, terminal and event log.
//
// Order of events for each command (kept from the original page):
//   1. the terminal output, the log lines and the coach card appear together,
//   2. the packets travel across the map, which still shows the OLD state,
//   3. only then is the new snapshot committed to state and drawn,
// so an ARP card changes at the moment its packet lands. All actions (commands,
// reset, walkthrough steps) run one at a time through the action queue.
//
// The worked example is a walkthrough player: the server sends a start snapshot and one
// frame per command, and the player steps through them (Back, Next, Play, Exit). While it
// runs the terminal is read-only and the live game is not touched. It starts like a new
// game and goes slowly: each step shows its banner, types the command, prints the output
// a line at a time, moves the packets at half speed and then holds, with a speed control
// (Slow, Normal, Step-by-step). With reduced motion it does not type or pulse and waits
// for Next.
//
// On a first visit the briefing card (if the level has one) and a scenario card come before the level, and from it an optional tour
// of the interface (tour/). Leaving either resets the level, so the log clock and the
// terminal start clean.
import { useCallback, useEffect, useRef, useState } from "react";
import { studentCalls } from "../api.js";
import { outputClass, stamp } from "../format.js";
import { useActionQueue } from "../hooks/useActionQueue.js";
import { useLevels } from "../hooks/useLevels.js";
import { useSteadyMap } from "../hooks/useSteadyMap.js";
import { useTheme } from "../hooks/useTheme.js";
import TopBar, { studentLinks } from "../components/TopBar.jsx";
import Drawer from "../components/Drawer.jsx";
import MapPanel from "../components/MapPanel.jsx";
import Terminal, { PROMPT } from "../components/Terminal.jsx";
import CommandPanel, { fillIn } from "../components/CommandPanel.jsx";
import DefencePanel from "../components/DefencePanel.jsx";
import MonitorPanel from "../components/MonitorPanel.jsx";
import QueuePanel from "../components/QueuePanel.jsx";
import LinkPanel from "../components/LinkPanel.jsx";
import PacketPanel from "../components/PacketPanel.jsx";
import EventLog from "../components/EventLog.jsx";
import ConfirmDialog from "../components/ConfirmDialog.jsx";
import BriefingCard from "../components/BriefingCard.jsx";
import SummaryCard from "../components/SummaryCard.jsx";
import IntroCard from "../components/IntroCard.jsx";
import { introWanted, markIntroSeen, takeTourRequest, tourOffered } from "../tour/firstRun.js";
import { markCompleted } from "../progress.js";
import { exampleSpeed, reducedMotion } from "../prefs.js";
import Tour from "../tour/Tour.jsx";
import { INTERFACE_TOUR, readOnly, stepsFor } from "../tour/steps.js";
import NetworkMap from "../map/NetworkMap.jsx";
import HostTip from "../map/HostTip.jsx";

/** What a walkthrough calls itself (a recording may bring its own), and how its lines look:
 *  its name, the text before the first step, log tag and class, terminal prompt. */
const EXAMPLE = {
  name: "Worked example", tag: "EXAMPLE", cls: "example", prompt: "[example] attacker#",
  intro: "The full solution, on a separate copy of the network. Your own game is unchanged. "
    + "Press Play to watch it, or Next to go one step at a time.",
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

const SUMMARY_DELAY_MS = 1200;
const NO_FRAMES = [];
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
/** Waits ``ms``, in short slices, giving up early once ``alive()`` turns false. */
const sleep = async (ms, alive) => {
  const end = Date.now() + ms;
  while (alive() && Date.now() < end) await wait(Math.min(100, end - Date.now()));
  return alive();
};

/**
 * @param {{levelId: string, route: import("../hooks/useRoute.js").Route,
 *          guard: {current: ?((to: string) => boolean)}, arrived?: boolean,
 *          calls?: typeof studentCalls, links?: typeof studentLinks, banner?: any,
 *          keys?: any, panel?: (act: object) => any,
 *          progress?: boolean, intros?: boolean, coached?: boolean}} props
 *   the level to play (such as "arp-1"), its route for the breadcrumb, the shell's
 *   leave guard, which this screen sets while a game is under way, and whether it was
 *   reached from another screen (then focus stays on the heading, not the terminal).
 *   ``calls`` are the requests it makes (a student's own game by default), ``links`` where
 *   other levels are, and ``banner`` a line in the top bar. ``panel`` draws a panel over the
 *   packet list and the log, from what it can do here, and ``keys`` are buttons beside Reset;
 *   with a panel the map keeps its height and the step player is in the panel. The rest is on
 *   for a student: ``progress`` remembers a won level, ``intros`` has the cards before the
 *   level and the tour, and ``coached`` the card under the terminal and the Hint and Worked
 *   Example buttons.
 */
export default function LevelScreen({
  levelId, route, guard, arrived = false, calls = studentCalls, links = studentLinks, banner, keys, panel,
  progress = true, intros = true, coached = true,
}) {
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
  useEffect(() => { if (won && progress) markCompleted(levelId); }, [won, progress, levelId]);
  // What the map draws: a snapshot and the hosts to highlight. The server leaves out the
  // addresses that have not been discovered.
  const [mapView, setMapView] = useState({ snap: null, spot: null });
  const [termLines, setTermLines] = useState([]);
  const [scrollTick, setScrollTick] = useState(0);
  const [log, setLog] = useState([]);
  // The walkthrough player, or null: {title, text, index, total, playing, busy, done}.
  const [walk, setWalk] = useState(null);
  const [briefingOpen, setBriefingOpen] = useState(false); // the Briefing button opens it
  // The introduction: "card" (the scenario card), "tour" or null (playing).
  // "card" (the scenario card), "tour", "asked" (Settings asked for the tour: it starts
  // once the level is loaded) or null. The automatic tour is interactive and starts the
  // level afresh at the end; the "?" button's and the briefing's tour is read-only.
  const [intro, setIntro] = useState(() => (!intros ? null : takeTourRequest() ? "asked" : introWanted(levelId) ? "card" : null));
  const [briefed, setBriefed] = useState(false); // the briefing card has been read
  const [offerTour] = useState(tourOffered); // decided before this level is marked seen
  const tourKind = useRef(/** @type {{readOnly: boolean, briefing: boolean, returnTo: string}} */ (null));
  const [tourSteps, setTourSteps] = useState([]);
  // The last command that finished, numbered, so the tour can tell when one has run.
  const [lastCommand, setLastCommand] = useState(null);
  const [tip, setTip] = useState({ host: null, via: null }); // host details tooltip
  const [card, setCoach] = useState(null); // the coach slot under the terminal
  const coach = coached ? card : null;
  const [summaryOpen, setSummaryOpen] = useState(false); // the end-of-level card
  const [confirmExample, setConfirmExample] = useState(false); // the worked-example dialog

  const nextId = useRef(0);
  const levelStart = useRef(Date.now());
  const history = useRef([]);
  const historyPos = useRef(0);
  const replaying = useRef(false); // a walkthrough is on screen
  const walkData = useRef(null); // the server's ExampleResponse
  const walkIndex = useRef(-1); // last frame drawn; -1 is the start snapshot
  const walkSeen = useRef(-1); // furthest frame reached
  const walkPlaying = useRef(false);
  const walkSpeed = useRef("slow"); // worked example: "slow", "normal" or "step"
  const walkAs = () => (walkData.current && walkData.current.as) || EXAMPLE;
  const walkGen = useRef(0); // bumped on exit or reset, so a step in progress stops
  const inputRef = useRef(null);
  const map = useRef(null); // imperative handle: map.current.animate(animations)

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

  /** @param {number} [walk]  the worked example's frame; none for the live game */
  const logEntry = (line, resp, walk = undefined) => {
    const fb = resp.feedback;
    const example = walk !== undefined;
    const cls = example ? walkAs().cls : "";
    addLog({
      level: fb.level, cls, walk, cmd: `${example ? walkAs().tag + " " : ""}${PROMPT} ${line}`, text: fb.message,
      details: fb.hint ? { hint: fb.hint } : undefined,
    });
    for (const ev of resp.events) {
      addLog({
        level: "event", cls, walk, tag: ev.kind, text: ev.text,
        details: { why: ev.why, trace: ev.trace },
      });
    }
  };
  const logNote = (text, level, note, extra = {}) =>
    addLog({ level, text, details: note ? { note } : undefined, ...extra });

  const animate = async (animations, opts) => {
    if (map.current) await map.current.animate(animations, opts);
  };

  // The goal bar, the panels about the level and the map, from the live game.
  const render = (snap) => {
    if (snap.level) setLevel(snap.level);
    setGameSnap(snap);
    setMapView({ snap, spot: null });
  };

  // ----- actions -------------------------------------------------------------------

  /** Run a line, or with ``pick`` the line the server picks: it answers as to a command, with
   *  the line, or with ``ran`` false if it ran nothing. */
  const runCommand = async (typed, pick = null) => {
    if (replaying.current) return; // the terminal is read-only during a walkthrough
    const echo = (line) => {
      termEcho(line);
      if (line.trim()) history.current.push(line);
      historyPos.current = history.current.length;
    };
    if (!pick) echo(typed);
    try {
      const resp = await (pick ? pick() : calls.command(typed));
      if (pick && !resp.ran) return;
      const line = pick ? resp.line : typed;
      if (pick) echo(line);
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
        const justWon = resp.snapshot.goal.met && !goalMet.current;
        render(resp.snapshot);
        if (justWon && resp.snapshot.summary) {
          // A moment to see the result on the map first.
          await wait(SUMMARY_DELAY_MS);
          setSummaryOpen(true);
        }
      }
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
      setCoach({ kind: "feedback", level: "error", text: err.message });
    }
    scrollTerminal();
  };

  /** ``reason`` tells the server's log why: "open", "begin" (the introduction ended) or "restart".
   *  ``request`` is another way to start again than from the level as it is. */
  const reset = async (focusTerminal = true, reason = "restart", request = () => calls.reset(levelId, reason)) => {
    try {
      const { snapshot } = await request();
      clearWalk();
      setCoach(null);
      levelStart.current = Date.now();
      setTermLines([]);
      setLog([]);
      if (inputRef.current) inputRef.current.value = "";
      history.current = [];
      historyPos.current = 0;
      hintsShown.current = [];
      render(snapshot);
      termWrite("This is a simulation: nothing touches your real network.", "term-dim");
      termWrite("Type help for commands.", "term-dim");
      logNote("New game started. Read the briefing, then use the terminal.", "info");
      for (const d of [snapshot.level.defence, ...(snapshot.level.more_defences || [])]) {
        if (d) logNote(`Defence: ${d.name}. ${d.line}`, "info");
      }
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
    }
    if (focusTerminal && inputRef.current) inputRef.current.focus();
  };

  // ----- the worked example ------------------------------------------------------

  const clearWalk = () => {
    walkPlaying.current = false;
    walkData.current = null;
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

  /** The banner's title and text at frame `i` of the walkthrough. A step without a caption
   *  says nothing before it runs, and what it showed once it is `done`. */
  const walkInfo = (i, done = false) => {
    if (i < 0) return { title: walkAs().name, text: walkAs().intro };
    const { title, caption, result } = walkData.current.frames[i];
    return { title: title || `Step ${i + 1}`, text: caption || (done && result) || "" };
  };
  /** The hosts frame `i` points out, or null. */
  const walkSpot = (i) => {
    const spot = i >= 0 && walkData.current.frames[i].spot;
    return spot && spot.length ? spot : null;
  };

  // Fetch the frames and show the start. It then waits for Next or Play.
  const startExampleWalk = async () => {
    let data;
    try {
      data = await calls.example();
    } catch (err) {
      logNote(err.message, "error");
      return;
    }
    walkData.current = data;
    walkIndex.current = -1;
    walkSeen.current = -1;
    walkGen.current += 1;
    walkSpeed.current = reducedMotion() ? "step" : exampleSpeed();
    replaying.current = true;
    setWalk({ ...walkInfo(-1), index: -1, total: data.frames.length, playing: false, done: false, speed: walkSpeed.current, name: walkAs().name });
    setCoach(null);
    termWrite(`--- ${walkAs().name.toLowerCase()} (your game is unchanged) ---`, "term-replay", -1);
    scrollTerminal();
    logNote(`${walkAs().name} started.`, "info", undefined, { cls: walkAs().cls, walk: -1 });
    setMapView({ snap: data.start, spot: null });
  };

  // Run the next frame: type it out, log it, move the packets, then draw it.
  const stepForward = async () => {
    const data = walkData.current;
    if (!data) return;
    const i = walkIndex.current + 1;
    if (i >= data.frames.length) return;
    const frame = data.frames[i];
    const last = i === data.frames.length - 1;
    const gen = walkGen.current;
    const alive = () => walkGen.current === gen && walkData.current === data; // not left or reset
    walkIndex.current = i;
    walkSeen.current = Math.max(walkSeen.current, i);
    setWalk((s) => s && { ...s, index: i, busy: true }); // Back and Next wait for the step
    // The banner and the spotlight first, then the command typed out, then the
    // output a line at a time, then the packets at the chosen speed.
    const pace = reducedMotion() ? STILL_PACE : PACE[walkSpeed.current];
    const info = walkInfo(i);
    setWalk((s) => s && { ...s, title: info.title, text: info.text });
    setCoach(null);
    setMapView((v) => ({ ...v, spot: walkSpot(i) }));
    if (!(await sleep(pace.hold, alive))) return;
    if (pace.type) {
      const lineId = termEcho("", walkAs().prompt, "term-replay", i, true);
      scrollTerminal();
      for (let k = 1; k <= frame.line.length; k++) {
        termSet(lineId, frame.line.slice(0, k), k < frame.line.length);
        await wait(pace.type);
        if (!alive()) return;
      }
    } else {
      termEcho(frame.line, walkAs().prompt, "term-replay", i);
    }
    scrollTerminal();
    setCoach(captionCard(i)); // what the parts of the command mean, if the step says
    if (!(await sleep(pace.pause, alive))) return;
    for (const out of frame.output) {
      termWrite(out, outputClass(out), i);
      scrollTerminal();
      if (pace.line && !(await sleep(pace.line, alive))) return;
    }
    logEntry(frame.line, frame, i);
    await animate(frame.animations, { speed: pace.speed, label: frame.packet_label || undefined });
    if (!alive()) return; // reset or exit while the packets moved
    setMapView({ snap: frame.snapshot, spot: walkSpot(i) });
    setCoach(captionCard(i, true));
    const { text } = walkInfo(i, true);
    setWalk((s) => s && { ...s, busy: false, text });
    if (last) {
      termWrite(`--- end of ${walkAs().name.toLowerCase()} ---`, "term-replay", i);
      scrollTerminal();
      logNote(`${walkAs().name} complete`, "summary", data.summary, { cls: walkAs().cls, walk: i });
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
    setMapView({ snap: i < 0 ? data.start : data.frames[i].snapshot, spot: walkSpot(i) });
    const info = walkInfo(i, true);
    setWalk((s) => s && { ...s, index: i, done: false, title: info.title, text: info.text });
    setCoach(captionCard(i, true));
    scrollTerminal();
  };

  // Next, with a pause between frames, until the end or until Pause is pressed.
  const autoPlay = async () => {
    const data = walkData.current;
    if (!data) return;
    if (walkSpeed.current === "step") return; // step-by-step: Next only
    const gen = walkGen.current;
    const playing = () => walkPlaying.current && walkGen.current === gen && walkData.current === data
      && walkSpeed.current !== "step";
    walkPlaying.current = true;
    setWalk((s) => s && { ...s, playing: true });
    while (playing() && walkIndex.current < data.frames.length - 1) {
      await stepForward();
      if (walkIndex.current >= data.frames.length - 1) break;
      const pause = reducedMotion() ? STILL_PACE.after : PACE[walkSpeed.current].after;
      await sleep(pause, playing);
    }
    walkPlaying.current = false;
    setWalk((s) => s && { ...s, playing: false });
  };

  // Back to the live game. Leaving the worked example also takes its lines out of the
  // terminal and the log (they hold addresses the student may not have found yet).
  const exitWalk = async () => {
    const data = walkData.current;
    if (!data) return;
    const seen = walkSeen.current + 1;
    const total = data.frames.length;
    const { name } = walkAs();
    clearWalk();
    setCoach(null);
    setTermLines((ls) => ls.filter((l) => l.walk === undefined));
    setLog((ls) => ls.filter((e) => e.walk === undefined));
    logNote(`${name} viewed (${seen === total ? `${total} steps` : `${seen} of ${total} steps`})`, "info");
    scrollTerminal();
    try {
      const { snapshot } = await calls.state();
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
      const h = await calls.hint(step + 1);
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
    enqueue(() => reset(!arrived, "open"));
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
    onTry: () => { stopWalk(); enqueue(exitWalk); enqueue(() => reset()); },
    onSpeed: (speed) => {
      walkSpeed.current = speed;
      if (speed === "step") stopPlaying();
      setWalk((s) => s && { ...s, speed });
    },
  };
  /** Change the live game some other way than by a command, and show how it is now. */
  const change = async (request) => {
    if (replaying.current) return;
    try {
      render((await request()).snapshot);
    } catch (err) {
      logNote(err.message, "error");
      termWrite(err.message, "term-dim");
      scrollTerminal();
    }
  };
  const steady = useSteadyMap(!!panel, !!level);
  const askExample = () => { if (!replaying.current) setConfirmExample(true); };
  const startExample = () => {
    setConfirmExample(false);
    enqueue(() => startExampleWalk());
  };
  // A command picked from the list goes into the terminal with its first gap selected.
  const pickCommand = (template) => {
    const { text, from, to } = fillIn(template);
    const input = inputRef.current;
    input.value = text;
    input.focus();
    input.setSelectionRange(from, to);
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
  const tourEvent = useCallback((e) => { if (e.type === "tour_started") calls.note("tour_open"); }, [calls]);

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
    enqueue(() => reset(true, "begin"));
  };

  // Before the level: the briefing card if it has one, then the scenario card.
  const briefing = intro === "card" && !!level && !!level.briefing && !briefed;
  useEffect(() => { if (briefing) calls.note("briefing_open"); }, [briefing, calls]);

  useEffect(() => { if (summaryOpen) calls.note("summary_open"); }, [summaryOpen, calls]);
  // Continue goes to the module's next level that can be played, or else to its level list.
  const { modules } = useLevels();
  const goOn = () => {
    const levels = (modules || []).flatMap((m) => (m.id === route.module ? m.levels : []));
    const next = levels.find((l) => l.number > Number(route.n) && l.status === "available");
    setSummaryOpen(false);
    window.location.hash = next ? links.level(route.module, next.number) : links.list(route.module);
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
        onSummary={gameSnap && gameSnap.summary && !walk ? () => setSummaryOpen(true) : null}
        briefingOpen={briefingOpen}
        onBriefing={() => setBriefingOpen((o) => !o)}
        theme={theme}
        onTheme={toggleTheme}
        onHelp={intros ? () => startTour("help-btn") : null}
        helpDisabled={!level || !!walk || intro !== null}
        links={links}
        banner={banner}
      />
      <main className="stage">
        <div {...steady}>
          <MapPanel
            snap={mapView.snap}
            walk={walk}
            {...walkControls}
            walkElsewhere={!!panel}
            briefingOpen={briefingOpen}
            drawer={<Drawer open={briefingOpen} level={level} goal={gameSnap && gameSnap.goal} onClose={closeBriefing}
              onTour={intros ? () => startTour("tour-again") : null} tourDisabled={!level || !!walk} />}
          >
            <NetworkMap ref={map} snap={mapView.snap} tipHost={tip.host} spot={mapView.spot} />
            <HostTip snap={mapView.snap} tip={tip} setTip={setTip} />
          </MapPanel>
          <DefencePanel defence={level && level.defence} more={level ? level.more_defences : undefined} />
          <MonitorPanel monitor={mapView.snap && mapView.snap.monitor} />
          <QueuePanel servers={mapView.snap ? mapView.snap.tcp : undefined} />
          <LinkPanel limits={mapView.snap ? mapView.snap.limits : undefined} player={mapView.snap ? mapView.snap.player : undefined} />
          <CommandPanel commands={level ? level.commands : []} disabled={!!walk} onPick={pickCommand} />
        </div>
        <div className="stage-right">
          <Terminal
            you={gameSnap && gameSnap.hosts.find((h) => h.name === gameSnap.player)}
            lines={termLines}
            scrollTick={scrollTick}
            inputRef={inputRef}
            onSubmit={onSubmit}
            onHistory={onHistory}
            onReset={() => { stopWalk(); enqueue(() => reset()); }}
            readOnly={!!walk}
            coach={coach}
            onDismissCoach={() => setCoach(null)}
            onHint={coached ? openHint : null}
            onNextHint={nextHint}
            hintDisabled={!gameSnap || gameSnap.goal.met || !!walk}
            onExample={!coached || (level && !level.has_example) ? null : askExample}
            exampleDisabled={!level || !!walk}
            keys={keys}
            readOnlyNote={panel && walk ? `${walk.name}: use the buttons in the panel` : undefined}
          />
          <PacketPanel frames={mapView.snap ? mapView.snap.frames : NO_FRAMES} />
          <EventLog entries={log} />
          {panel && panel({
            level, walk, controls: { ...walkControls, onTry: null }, goal: gameSnap && gameSnap.goal,
            replay: () => enqueue(startExampleWalk),
            runPicked: (pick) => enqueue(() => runCommand("", pick)),
            change: (request) => enqueue(() => change(request)),
            restart: (request) => { stopWalk(); enqueue(() => reset(false, "restart", request)); },
          })}
        </div>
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
      <SummaryCard open={summaryOpen} title={level ? level.title : ""} summary={gameSnap && gameSnap.summary}
        onContinue={goOn} onClose={() => setSummaryOpen(false)} />
      <BriefingCard open={briefing} text={level && level.briefing} onContinue={() => setBriefed(true)} />
      <IntroCard open={intro === "card" && !!level && !briefing} level={level} snap={gameSnap} offerTour={offerTour} onTour={() => startTour()} onSkip={endIntro} />
      {intro === "tour" && tourSteps.length > 0 && (
        <Tour steps={tourSteps} lastCommand={lastCommand} tipHost={tip.host} onEnd={endIntro} onEvent={tourEvent}
          doneLabel={tourKind.current && tourKind.current.readOnly ? "Done" : "Start level"} />
      )}
    </>
  );
}
