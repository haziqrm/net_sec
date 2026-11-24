// Map panel: header, walkthrough banner, the map (with the briefing drawer over its
// left side), the walkthrough stepper, then the status line and a legend of the cable
// states currently shown.
import { presentStates, statusOf } from "../format.js";

const TITLE = { defended: "Replay: defended network.", example: "Worked example." };

/** Worked-example speeds. Step-by-step never plays on its own: only Next moves it. */
const SPEEDS = [["slow", "Slow"], ["normal", "Normal"], ["step", "Step-by-step"]];

/**
 * @typedef {{mode: "defended"|"example", text: string, title?: string, index: number, total: number,
 *            playing: boolean, busy: boolean, done: boolean, speed?: string}} Walk
 */

const where = (walk) => (walk.index < 0 ? `Ready: ${walk.total} steps` : `Step ${walk.index + 1} of ${walk.total}`);

/** Back, Next, Play/Pause, the speed (worked example) and Exit, under the map. */
function Stepper({ walk, onBack, onNext, onAuto, onExit, onTry, onSpeed }) {
  const example = walk.mode === "example";
  const canPlay = !example || walk.speed !== "step";
  return (
    <div id="stepper" className="stepper" role="group" aria-label={TITLE[walk.mode]}>
      <button id="walk-back" type="button" onClick={onBack} disabled={walk.index < 0 || walk.playing || walk.busy}>Back</button>
      {/* The worked example shows where it is in the large banner above the map. */}
      {!example && <span id="walk-pos" className="stepper-pos" aria-live="polite">{where(walk)}</span>}
      {/* At the end, Next and Play make way for what to do next. */}
      {!walk.done && (
        <>
          <button id="walk-next" type="button" onClick={onNext} disabled={walk.playing || walk.busy}>Next</button>
          {canPlay && (
            <button id="walk-auto" type="button" onClick={onAuto} aria-pressed={walk.playing}>
              {walk.playing ? "Pause" : example ? "Play" : "Auto-play"}
            </button>
          )}
          {example && (
            <div className="speed" role="radiogroup" aria-label="Speed">
              {SPEEDS.map(([key, text]) => (
                <button key={key} id={`speed-${key}`} type="button" role="radio" aria-checked={walk.speed === key}
                  onClick={() => onSpeed(key)}>{text}</button>
              ))}
            </div>
          )}
        </>
      )}
      <span className="stepper-gap" />
      {walk.done && walk.mode === "example" && (
        <button id="walk-try" type="button" className="stepper-go primary" onClick={onTry}>Reset and try it yourself</button>
      )}
      <button id="walk-exit" type="button" onClick={onExit}>Back to your game</button>
    </div>
  );
}

export default function MapPanel({
  snap, walk, onBack, onNext, onAuto, onExit, onTry, onSpeed, defence, onDefence, briefingOpen, drawer, children,
}) {
  const status = snap ? statusOf(snap) : { text: "Status: …", cls: "" };
  const example = !!walk && walk.mode === "example";
  return (
    <section className={"panel plate map-panel" + (walk ? " replaying" : "")} aria-label="Network map">
      <div className="panel-head">
        {/* In the worked example the head carries the large step line; the panel's own
            heading stays for screen readers. */}
        <h2 className={example ? "sr-only" : undefined}>Network</h2>
        {example && (
          <div className="walk-head">
            <span id="walk-pos" className="walk-pos" aria-live="polite">{where(walk)}</span>
            <h3 id="walk-title" className="walk-title">{walk.title}</h3>
          </div>
        )}
        {/* Restarts the level with the defence on or off (after a confirm). */}
        <button
          id="defence-switch"
          type="button"
          className="switch"
          role="switch"
          aria-checked={defence}
          onClick={onDefence}
          disabled={!!walk}
        >
          <span className="switch-label">Defence</span>
          <span className="switch-track" aria-hidden="true"><span className="switch-knob" /></span>
          <span className="switch-state">{defence ? "On" : "Off"}</span>
        </button>
      </div>
      <div id="replay-banner" className={"replay-banner" + (example ? " walk-banner" : "")} hidden={!walk}>
        {example && <p id="replay-text" className="walk-caption">{walk.text}</p>}
        {walk && walk.mode !== "example" && (
          <div>
            <strong>{TITLE[walk.mode]}</strong> <span id="replay-text">{walk.text}</span>
          </div>
        )}
      </div>
      <div className={"map-wrap" + (briefingOpen ? " drawer-open" : "")}>
        {children}
        {drawer}
      </div>
      {walk && <Stepper walk={walk} onBack={onBack} onNext={onNext} onAuto={onAuto} onExit={onExit} onTry={onTry} onSpeed={onSpeed} />}
      <div className="map-foot">
        <p id="status-line" className={("status-line " + status.cls).trim()} aria-live="polite">{status.text}</p>
        {/* Only the cable states on the map right now. */}
        <div className="legend" aria-label="Cable states on the map">
          {(snap ? presentStates(snap) : []).map((name) => (
            <span key={name} data-state={name}><i className={`sw sw-${name}`} />{name}</span>
          ))}
        </div>
      </div>
    </section>
  );
}
