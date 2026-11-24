// Map panel: header, walkthrough banner, the map (with the briefing drawer over its
// left side), the walkthrough stepper, then the status line and a legend of the cable
// states currently shown.
import { presentStates, statusOf } from "../format.js";

const TITLE = { defended: "Replay: defended network.", example: "Worked example." };

/**
 * @typedef {{mode: "defended"|"example", text: string, index: number, total: number,
 *            playing: boolean, busy: boolean, done: boolean}} Walk
 */

/** Back, step count, Next, Auto-play and Exit, under the map while a walkthrough is on. */
function Stepper({ walk, onBack, onNext, onAuto, onExit, onTry }) {
  const where = walk.index < 0 ? `Ready: ${walk.total} steps` : `Step ${walk.index + 1} of ${walk.total}`;
  return (
    <div id="stepper" className="stepper" role="group" aria-label={TITLE[walk.mode]}>
      <button id="walk-back" type="button" onClick={onBack} disabled={walk.index < 0 || walk.playing || walk.busy}>Back</button>
      <span id="walk-pos" className="stepper-pos" aria-live="polite">{where}</span>
      {/* At the end, Next and Auto-play make way for what to do next. */}
      {!walk.done && (
        <>
          <button id="walk-next" type="button" onClick={onNext} disabled={walk.playing || walk.busy}>Next</button>
          <button id="walk-auto" type="button" onClick={onAuto} aria-pressed={walk.playing}>
            {walk.playing ? "Pause" : "Auto-play"}
          </button>
        </>
      )}
      <span className="stepper-gap" />
      {walk.done && walk.mode === "example" && (
        <button id="walk-try" type="button" className="stepper-go" onClick={onTry}>Reset and try it yourself</button>
      )}
      <button id="walk-exit" type="button" onClick={onExit}>Back to your game</button>
    </div>
  );
}

export default function MapPanel({
  snap, walk, onBack, onNext, onAuto, onExit, onTry, defence, onDefence, briefingOpen, drawer, children,
}) {
  const status = snap ? statusOf(snap) : { text: "Status: …", cls: "" };
  return (
    <section className={"panel plate map-panel" + (walk ? " replaying" : "")} aria-label="Network map">
      <div className="panel-head">
        <h2>Network</h2>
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
      <div id="replay-banner" className="replay-banner" hidden={!walk}>
        {walk && (
          <div>
            <strong>{TITLE[walk.mode]}</strong> <span id="replay-text">{walk.text}</span>
          </div>
        )}
      </div>
      <div className={"map-wrap" + (briefingOpen ? " drawer-open" : "")}>
        {children}
        {drawer}
      </div>
      {walk && <Stepper walk={walk} onBack={onBack} onNext={onNext} onAuto={onAuto} onExit={onExit} onTry={onTry} />}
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
