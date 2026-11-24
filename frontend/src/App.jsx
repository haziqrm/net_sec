// ARP Level 1 page: top bar, map, terminal and event log.
//
// Order of events for each command (kept from the original page):
//   1. the terminal output and the log lines appear,
//   2. the packets travel across the map, which still shows the OLD state,
//   3. only then is the new snapshot committed to state and drawn,
// so an ARP card changes at the moment its packet lands. All actions (commands,
// reset, replay) run one at a time through the action queue.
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
import NetworkMap from "./map/NetworkMap.jsx";
import HostTip from "./map/HostTip.jsx";

const REPLAY_PROMPT = "[replay] attacker#";
const FRAME_PAUSE_MS = 600;
const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export default function App() {
  const { theme, toggle: toggleTheme } = useTheme();
  const enqueue = useActionQueue();

  const [level, setLevel] = useState(null);
  const [gameSnap, setGameSnap] = useState(null); // drives the goal bar and drawer
  const [mapView, setMapView] = useState({ snap: null, reveal: null }); // what the map draws
  const [termLines, setTermLines] = useState([]);
  const [scrollTick, setScrollTick] = useState(0);
  const [log, setLog] = useState([]);
  const [replay, setReplay] = useState({ on: false, text: "" });
  const [briefingOpen, setBriefingOpen] = useState(true);
  const [tip, setTip] = useState({ host: null, via: null }); // host details tooltip
  const [coach, setCoach] = useState(null); // the coach slot under the terminal

  const nextId = useRef(0);
  const levelStart = useRef(Date.now());
  const history = useRef([]);
  const historyPos = useRef(0);
  const replaying = useRef(false);
  const inputRef = useRef(null);
  const map = useRef(null); // imperative handle: map.current.animate(animations)

  // What the student has found out in this game. The map hides the attacker's own
  // address until ip addr works, and the other hosts' addresses until arp-scan does.
  const discovered = useRef({ self: false, scan: false });

  // Hints: for each goal step, how many levels the student has opened (0 to 3).
  const hintsShown = useRef([]);

  // ----- terminal and log helpers (append only) ---------------------------------
  const id = () => ++nextId.current;
  const termWrite = (text, cls = "") => setTermLines((ls) => [...ls, { id: id(), text, cls }]);
  const termEcho = (text, prompt = PROMPT, cls = "term-echo") =>
    setTermLines((ls) => [...ls, { id: id(), echo: true, prompt, text, cls }]);
  const scrollTerminal = () => setScrollTick((t) => t + 1);
  const addLog = (entry) => setLog((ls) => [...ls, { id: id(), time: stamp(levelStart.current), ...entry }]);

  const logEntry = (line, resp, isReplay = false) => {
    const fb = resp.feedback;
    const cls = isReplay ? "replay" : "";
    addLog({
      level: fb.level, cls, cmd: `${isReplay ? "REPLAY " : ""}${PROMPT} ${line}`, text: fb.message,
      details: fb.hint ? { hint: fb.hint } : undefined,
    });
    for (const ev of resp.events) {
      addLog({
        level: "event", cls, tag: ev.kind, text: ev.text,
        details: { why: ev.why, trace: ev.trace },
        // In the replay, open the checks behind a rejection: they are the point of it.
        open: isReplay && ev.kind === "rejected",
      });
    }
  };
  const logNote = (text, level, note) => addLog({ level, text, details: note ? { note } : undefined });

  const animate = async (animations) => {
    if (map.current) await map.current.animate(animations);
  };

  // The goal bar and the map, from the live game.
  const render = (snap) => {
    setGameSnap(snap);
    setMapView({ snap, reveal: { ...discovered.current } });
  };

  // ----- actions -------------------------------------------------------------------

  const showReplayView = (on, text = "") => {
    replaying.current = on;
    setReplay({ on, text });
  };

  const backToGame = async () => {
    try {
      const { snapshot } = await getState();
      showReplayView(false);
      render(snapshot);
      termWrite("--- back to your game ---", "term-replay");
    } catch (err) {
      logNote(err.message, "error");
    }
  };

  const runCommand = async (line) => {
    if (replaying.current) await backToGame();
    termEcho(line);
    if (line.trim()) history.current.push(line);
    historyPos.current = history.current.length;
    try {
      const resp = await sendCommand(line);
      for (const out of resp.output) termWrite(out, outputClass(out));
      if (resp.status !== "empty") {
        logEntry(line, resp);
        // Packets travel on the old map; the new state is drawn once they land.
        await animate(resp.animations);
        if (resp.status === "ok") {
          const name = line.trim().split(/\s+/)[0];
          if (name === "ip") discovered.current.self = true;
          if (name === "arp-scan") discovered.current.scan = true;
        }
        render(resp.snapshot);
        // What happened, next to where the student is typing (also in the log). An open
        // hint stays while its step is still to do; the feedback is in the log anyway.
        const feedback = { kind: "feedback", level: resp.feedback.level, text: resp.feedback.message, detail: resp.feedback.hint };
        const steps = resp.snapshot.goal.steps;
        setCoach((c) => (c && c.kind === "hint" && !steps[c.step].met ? c : feedback));
      }
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
      setCoach({ kind: "feedback", level: "error", text: err.message });
    }
    scrollTerminal();
  };

  const reset = async () => {
    try {
      const { snapshot } = await resetGame();
      showReplayView(false);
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
    } catch (err) {
      termWrite(err.message, "term-dim");
      logNote(err.message, "error");
    }
    if (inputRef.current) inputRef.current.focus();
  };

  // Re-runs the winning commands against a network where the victim has a static ARP
  // entry for the gateway. The live game on the server is not changed.
  const runReplay = async () => {
    let data;
    try {
      data = await getReplay();
    } catch (err) {
      logNote(err.message, "error");
      return;
    }
    const whose = data.source === "yours" ? "your winning commands" : "the recorded solution";
    showReplayView(true, `The victim now has a locked entry for the gateway. Re-running ${whose}…`);
    setCoach(null); // the replay explains itself in its banner and the log
    termWrite("--- replay with a static ARP entry (your game is unchanged) ---", "term-replay");
    logNote(`Replay started: ${whose} against the defended network.`, "info");

    setMapView({ snap: data.start, reveal: null });
    await wait(FRAME_PAUSE_MS);

    for (const frame of data.frames) {
      termEcho(frame.line, REPLAY_PROMPT, "term-replay");
      for (const out of frame.output) termWrite(out, outputClass(out));
      scrollTerminal();
      logEntry(frame.line, frame, true);
      await animate(frame.animations);
      setMapView({ snap: frame.snapshot, reveal: null });
      await wait(FRAME_PAUSE_MS);
    }

    termWrite("--- end of replay ---", "term-replay");
    scrollTerminal();
    logNote(data.goal_met ? "The defence did not stop the attack." : "Why the attack failed", "summary", data.summary);
    setReplay((r) => ({ ...r, text: data.summary }));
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
        replaying={replay.on}
        onReplay={() => enqueue(runReplay)}
        theme={theme}
        onTheme={toggleTheme}
      />
      <main className="stage">
        <MapPanel
          snap={mapView.snap}
          replay={replay}
          onBack={() => enqueue(backToGame)}
          briefingOpen={briefingOpen}
          drawer={<Drawer open={briefingOpen} level={level} goal={gameSnap && gameSnap.goal} onClose={closeBriefing} />}
        >
          <NetworkMap ref={map} snap={mapView.snap} reveal={mapView.reveal} tipHost={tip.host} />
          <HostTip snap={mapView.snap} reveal={mapView.reveal} tip={tip} setTip={setTip} />
        </MapPanel>
        <Terminal
          lines={termLines}
          scrollTick={scrollTick}
          inputRef={inputRef}
          onSubmit={onSubmit}
          onHistory={onHistory}
          onReset={() => enqueue(reset)}
          coach={coach}
          onDismissCoach={() => setCoach(null)}
          onHint={openHint}
          onNextHint={nextHint}
          hintDisabled={!gameSnap || gameSnap.goal.met || replay.on}
        />
        <EventLog entries={log} />
      </main>
    </>
  );
}
