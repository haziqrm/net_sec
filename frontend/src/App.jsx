// ARP Level 1 page: top bar, map, terminal and event log.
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
// through them (Back, Next, Auto-play, Exit). While it runs the terminal is
// read-only and the map shows every address; the live game is not touched.
import { useCallback, useEffect, useRef, useState } from "react";
import { getReplay, getState, postHint, resetGame, sendCommand } from "./api.js";
import { outputClass, stamp } from "./format.js";
import { useActionQueue } from "./hooks/useActionQueue.js";
import { useTheme } from "./hooks/useTheme.js";
import TopBar from "./components/TopBar.jsx";
import Drawer from "./components/Drawer.jsx";
import MapPanel from "./components/MapPanel.jsx";
import Terminal, { PROMPT } from "./components/Terminal.jsx";
import EventLog from "./components/EventLog.jsx";
import ConfirmDialog from "./components/ConfirmDialog.jsx";
import NetworkMap from "./map/NetworkMap.jsx";
import HostTip from "./map/HostTip.jsx";

const FRAME_PAUSE_MS = 600;
const REVEAL_MS = 800; // worked example: time between hosts appearing after arp-scan
const CAPTION_PAUSE_MS = 2600; // auto-play in the worked example: time to read the caption

/** How each walkthrough looks: log tag and class, terminal prompt, auto-play pause. */
const WALK = {
  defended: { tag: "REPLAY", cls: "replay", prompt: "[replay] attacker#", pause: FRAME_PAUSE_MS },
  example: { tag: "EXAMPLE", cls: "example", prompt: "[example] attacker#", pause: CAPTION_PAUSE_MS },
};
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export default function App() {
  const { theme, toggle: toggleTheme } = useTheme();
  const enqueue = useActionQueue();

  const [level, setLevel] = useState(null);
  const [gameSnap, setGameSnap] = useState(null); // drives the goal bar and drawer
  // What the map draws: a snapshot, what may be shown of it, and hosts to highlight.
  const [mapView, setMapView] = useState({ snap: null, reveal: null, spot: null });
  const [termLines, setTermLines] = useState([]);
  const [scrollTick, setScrollTick] = useState(0);
  const [log, setLog] = useState([]);
  // The walkthrough player, or null: {mode, intro, text, index, total, playing, busy, done}.
  const [walk, setWalk] = useState(null);
  const [briefingOpen, setBriefingOpen] = useState(true);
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
  const inputRef = useRef(null);
  const map = useRef(null); // imperative handle: map.current.animate(animations)

  // What the student has found out in this game. The map hides the attacker's own
  // address until ip addr works, and the other hosts' addresses until arp-scan does.
  const discovered = useRef({ self: false, scan: false });

  // Hints: for each goal step, how many levels the student has opened (0 to 3).
  const hintsShown = useRef([]);

  // ----- terminal and log helpers (append only) ---------------------------------
  const id = () => ++nextId.current;
  // `walk` marks terminal lines and log entries that belong to a walkthrough frame, so
  // Back can take them away again (and leaving the worked example removes them all).
  const termWrite = (text, cls = "", walk = undefined) => setTermLines((ls) => [...ls, { id: id(), text, cls, walk }]);
  const termEcho = (text, prompt = PROMPT, cls = "term-echo", walk = undefined) =>
    setTermLines((ls) => [...ls, { id: id(), echo: true, prompt, text, cls, walk }]);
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

  const animate = async (animations) => {
    if (map.current) await map.current.animate(animations);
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

  const reset = async (withDefence = defence.current) => {
    try {
      const { snapshot } = await resetGame(withDefence);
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
        logNote("The defence is on: the victim has a locked (static) ARP entry for the gateway.", "info");
      }
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
    }
    if (inputRef.current) inputRef.current.focus();
  };

  // ----- the walkthrough player (defended replay and worked example) -------------

  const clearWalk = () => {
    walkPlaying.current = false;
    walkData.current = null;
    walkMode.current = null;
    replaying.current = false;
    setWalk(null);
  };

  /** The coach card for the worked example at frame `i` (-1 before the first). */
  const captionCard = (i, done = false) => {
    const data = walkData.current;
    if (i < 0) {
      return { kind: "caption", step: 0, total: data.frames.length,
               text: "Press Next to run the first command, or Auto-play to run them all." };
    }
    const frame = data.frames[i];
    return { kind: "caption", step: i + 1, total: data.frames.length, text: frame.caption,
             detail: done && frame.result ? frame.result : undefined };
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
    return frame.output.map((l) => byIp[l.trim().split(/\s+/)[0]]).filter((n) => n && n !== "attacker");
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
    replaying.current = true;
    let intro, header, note;
    if (mode === "defended") {
      const whose = data.source === "yours" ? "your winning commands" : "the recorded solution";
      intro = `The victim now has a locked entry for the gateway. Re-running ${whose}…`;
      header = "--- replay with a static ARP entry (your game is unchanged) ---";
      note = `Replay started: ${whose} against the defended network.`;
    } else {
      intro = "The full solution, on a separate copy of the network. Your own game is unchanged.";
      header = "--- worked example (your game is unchanged) ---";
      note = "Worked example started.";
    }
    setWalk({ mode, intro, text: intro, index: -1, total: data.frames.length, playing: false, done: false });
    // The replay explains itself in its banner and the log; the example uses the coach.
    setCoach(mode === "example" ? captionCard(-1) : null);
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
    walkIndex.current = i;
    walkSeen.current = Math.max(walkSeen.current, i);
    if (mode === "example") setCoach(captionCard(i));
    setWalk((s) => s && { ...s, index: i, busy: true }); // Back and Next wait for the packets
    termEcho(frame.line, w.prompt, "term-replay", i);
    for (const out of frame.output) termWrite(out, outputClass(out), i);
    scrollTerminal();
    logEntry(frame.line, frame, w, i);
    await animate(frame.animations);
    if (walkData.current !== data) return; // reset or exit while the packets moved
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
    const spot = after && after.self && !before.self ? ["attacker"] : null;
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
    setMapView({ snap: i < 0 ? data.start : data.frames[i].snapshot, reveal: walkReveal(i), spot: null });
    setWalk((s) => s && { ...s, index: i, done: false, text: s.intro });
    if (walkMode.current === "example") setCoach(captionCard(i, true));
    scrollTerminal();
  };

  // Next, with a pause between frames, until the end or until Pause is pressed.
  const autoPlay = async () => {
    const data = walkData.current;
    if (!data) return;
    walkPlaying.current = true;
    setWalk((s) => s && { ...s, playing: true });
    const pause = WALK[walkMode.current].pause;
    while (walkPlaying.current && walkData.current === data && walkIndex.current < data.frames.length - 1) {
      await stepForward();
      if (walkIndex.current < data.frames.length - 1) await wait(pause);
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
  // Hint opens the first unmet goal step at the level the student last reached (level 1
  // the first time). Next hint goes one level further. Each level is recorded once.

  const hintCard = (step, hint) => {
    const hints = level.hints[step];
    return { kind: "hint", step, hint, total: hints.length, text: hints[hint - 1] };
  };

  const recordHint = async (step, hint) => {
    hintsShown.current[step] = hint;
    addLog({ level: "info", text: `Hint used (step ${step + 1}, level ${hint})` });
    try {
      await postHint(step + 1, hint);
    } catch (err) {
      logNote(err.message, "error");
    }
  };

  const openHint = () => {
    if (!level || !gameSnap || gameSnap.goal.met || replaying.current) return;
    const step = gameSnap.goal.steps.findIndex((s) => !s.met);
    if (step < 0 || !level.hints[step] || !level.hints[step].length) return;
    let shown = hintsShown.current[step] || 0;
    if (!shown) {
      shown = 1;
      recordHint(step, shown);
    }
    setCoach(hintCard(step, shown));
  };

  const nextHint = () => {
    if (!coach || coach.kind !== "hint" || coach.hint >= coach.total) return;
    const hint = coach.hint + 1;
    recordHint(coach.step, hint);
    setCoach(hintCard(coach.step, hint));
  };

  // ----- wiring --------------------------------------------------------------------

  // Start a fresh game once on load (the guard keeps React's dev double-run to one reset).
  const started = useRef(false);
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    enqueue(reset);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    if (level) document.title = level.title;
  }, [level]);

  const onSubmit = (line) => enqueue(() => runCommand(line));
  // Pause stops auto-play at once; the other buttons stop it, then wait their turn.
  const stopPlaying = () => { walkPlaying.current = false; };
  const walkControls = {
    onBack: () => { stopPlaying(); enqueue(stepBack); },
    onNext: () => { stopPlaying(); enqueue(stepForward); },
    onAuto: () => (walkPlaying.current ? stopPlaying() : enqueue(autoPlay)),
    onExit: () => { stopPlaying(); enqueue(exitWalk); },
    onTry: () => { stopPlaying(); enqueue(exitWalk); enqueue(reset); },
  };
  const askExample = () => { if (!replaying.current) setConfirmExample(true); };
  const askDefence = () => { if (!replaying.current) setConfirmDefence(true); };
  const switchDefence = () => {
    setConfirmDefence(false);
    enqueue(() => reset(!defence.current));
  };
  const defenceOn = !!(gameSnap && gameSnap.defence);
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

  const closeBriefing = useCallback(() => {
    setBriefingOpen(false);
    document.getElementById("briefing-btn")?.focus();
  }, []);

  return (
    <>
      <TopBar
        level={level}
        goal={gameSnap && gameSnap.goal}
        briefingOpen={briefingOpen}
        onBriefing={() => setBriefingOpen((o) => !o)}
        replaying={!!walk}
        onReplay={() => enqueue(() => startWalk("defended"))}
        theme={theme}
        onTheme={toggleTheme}
      />
      <main className="stage">
        <MapPanel
          defence={defenceOn}
          onDefence={askDefence}
          snap={mapView.snap}
          walk={walk}
          {...walkControls}
          briefingOpen={briefingOpen}
          drawer={<Drawer open={briefingOpen} level={level} goal={gameSnap && gameSnap.goal} onClose={closeBriefing} />}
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
          onReset={() => { stopPlaying(); enqueue(reset); }}
          readOnly={walk ? walk.mode : null}
          coach={coach}
          onDismissCoach={() => setCoach(null)}
          onHint={openHint}
          onNextHint={nextHint}
          hintDisabled={!gameSnap || gameSnap.goal.met || !!walk}
          onExample={askExample}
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
          ? "This restarts the level without the static ARP entry, so the victim believes forged replies again. Your progress in this game is lost."
          : "This restarts the level with a static (locked) ARP entry for the gateway on the victim, so it rejects forged replies. Your progress in this game is lost."}
        confirmLabel={defenceOn ? "Restart with defence off" : "Restart with defence on"}
        onConfirm={switchDefence}
        onClose={() => setConfirmDefence(false)}
      />
    </>
  );
}
