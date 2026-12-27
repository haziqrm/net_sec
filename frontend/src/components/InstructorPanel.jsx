// The lecturer's panel, over the packet list and the event log. Three pages: the guide (the
// goal, every hint and the solution), the replay (the solution on a copy, or run in the live
// game) and the network (its defences, the addresses, what was edited). Undo and Reset are under
// all of them. What it says about the level, its defences and its edits is the server's text.
import { useState } from "react";
import WithCode from "./Code.jsx";
import { Stepper, WalkBanner } from "./MapPanel.jsx";
import Mark from "./Mark.jsx";
import { Hexagon } from "./PixelIcons.jsx";

const PAGES = [["guide", "Guide"], ["replay", "Replay"], ["network", "Network"]];

/** The recorded lines; ``next`` is the one that runs next in the live game, from 1. */
function Solution({ lines, next }) {
  return (
    <ol id="instructor-solution" className="solution">
      {lines.map((line, i) => (
        <li key={i} className={next === i + 1 ? "is-next" : undefined} aria-current={next === i + 1 ? "step" : undefined}>
          <code>{line}</code>{next === i + 1 && <span className="chip">next</span>}
        </li>
      ))}
    </ol>
  );
}

function GuidePage({ guide, goal }) {
  return (
    <>
      <p id="instructor-goal">{guide.goal.text}</p>
      {guide.goal.steps.map((step, i) => {
        const met = goal ? goal.steps[i].met : step.met; // the live game's, once its packets have landed
        return (
          <section key={i} className="guide-step">
            <h3 className={met ? "met" : undefined}>
              <Mark name={met ? "tick" : "open"} /><span>{step.text}</span>
              <span className="sr-only">{met ? " (done)" : " (to do)"}</span>
            </h3>
            <ol className="guide-hints">{step.hints.map((h, k) => <li key={k}><WithCode text={h} /></li>)}</ol>
          </section>
        );
      })}
      <h3>Solution</h3>
      <Solution lines={guide.solution} next={guide.next} />
    </>
  );
}

function ReplayPage({ guide, answer, act, calls }) {
  if (act.walk) {
    return <div className="panel-walk"><WalkBanner walk={act.walk} /><Stepper walk={act.walk} {...act.controls} /></div>;
  }
  const run = (anyway) => act.runPicked(() => calls.next(anyway));
  return (
    <>
      {guide.warning && <p id="replay-warning" className="panel-note">{guide.warning}</p>}
      <div className="panel-keys">
        <button id="replay-start" type="button" onClick={act.replay}>Replay on a copy</button>
        <button id="replay-next" type="button" className="primary" disabled={!guide.next} onClick={() => run(false)}>Run next step live</button>
      </div>
      {answer.reset_first && (
        <div id="replay-offer" className="panel-note" role="alert">
          <p>{answer.reset_first}</p>
          <div className="panel-keys">
            <button id="offer-undo" type="button" className="primary" onClick={() => act.restart(calls.undo)}>Undo my attack</button>
            <button id="offer-anyway" type="button" onClick={() => run(true)}>Run it anyway</button>
          </div>
        </div>
      )}
      {answer.end && <p id="replay-end" className="panel-note">{answer.end.ending}</p>}
      <Solution lines={guide.solution} next={guide.next} />
    </>
  );
}

function NetworkPage({ about, labels, revealed, onReveal, act, calls }) {
  return (
    <>
      {about.defences.map((d) => (
        <button key={d.n} id={`switch-${d.n}`} type="button" role="switch" aria-checked={d.on} className="switch"
          disabled={!!act.walk} onClick={() => act.change(() => calls.defence(d.n, !d.on))}>
          <span className="switch-name">{d.name}</span>
          {labels[d.name] && <span className="chip">{labels[d.name]}</span>}
          <span className="switch-state">{d.on ? "On" : "Off"}</span>
        </button>
      ))}
      {!about.defences.length && <p>This level has no defence of its own.</p>}
      <button id="switch-reveal" type="button" role="switch" aria-checked={revealed} className="switch"
        disabled={!!act.walk} onClick={() => act.change(() => onReveal(!revealed))}>
        <span className="switch-name">Reveal addresses</span>
        <span className="switch-state">{revealed ? "On" : "Off"}</span>
      </button>
      <h3>Edits</h3>
      {about.edits.length ? (
        <ul id="instructor-edits" className="edit-list">{about.edits.map((e, i) => <li key={i}>{e.text}</li>)}</ul>
      ) : <p id="instructor-unedited">None: the level is as the students have it.</p>}
    </>
  );
}

/**
 * @param {{now: {about: import("../instructor.js").About, guide: import("../instructor.js").Guide, response: any},
 *          labels: Record<string, string>, revealed: boolean, onReveal: (on: boolean) => Promise<any>,
 *          calls: ReturnType<typeof import("../instructor.js").lecturerCalls>, act: any}} props
 *   ``now`` is the server's last answer, ``labels`` what kind of defence each one is, and
 *   ``act`` what the level screen can do (LevelScreen.jsx)
 */
export default function InstructorPanel({ now, labels, revealed, onReveal, calls, act }) {
  const [page, setPage] = useState("guide");
  const { about, guide, response } = now;
  return (
    <section id="instructor-panel" className="panel plate instructor-panel" aria-label="Instructor panel">
      <div className="panel-head"><Hexagon /><h2>Instructor</h2></div>
      <div className="panel-tabs" role="tablist" aria-label="Instructor panel">
        {PAGES.map(([key, name]) => (
          <button key={key} id={`tab-${key}`} type="button" role="tab" aria-selected={page === key} aria-controls="instructor-page"
            onClick={() => setPage(key)}>{name}</button>
        ))}
      </div>
      {about.notice && <p id="instructor-notice" className="panel-notice">{about.notice}</p>}
      <div id="instructor-page" className="panel-page" role="tabpanel" aria-labelledby={`tab-${page}`} tabIndex={0}>
        {page === "guide" && <GuidePage guide={guide} goal={act.goal} />}
        {page === "replay" && <ReplayPage guide={guide} answer={response} act={act} calls={calls} />}
        {page === "network" && (
          <NetworkPage about={about} labels={labels} revealed={revealed} onReveal={onReveal} act={act} calls={calls} />
        )}
      </div>
      <div className="panel-keys panel-foot">
        <button id="instructor-undo" type="button" disabled={!!act.walk} onClick={() => act.restart(calls.undo)}>Undo my attack</button>
        <button id="instructor-reset" type="button" className="danger" onClick={() => act.restart()}>Reset</button>
      </div>
    </section>
  );
}
