// Map panel: title bar, a legend of the cable states currently shown, the worked
// example's banner, the map (with the briefing drawer over its left side), the example's
// stepper, then the status line. A screen with another place for the banner and the stepper
// says so with ``walkElsewhere``.
import { presentStates, statusOf } from "../format.js";
import { Hexagon } from "./PixelIcons.jsx";

/** Worked-example speeds. Step-by-step never plays on its own: only Next moves it. */
const SPEEDS = [["slow", "Slow"], ["normal", "Normal"], ["step", "Step-by-step"]];

/**
 * @typedef {{text: string, title: string, index: number, total: number,
 *            playing: boolean, busy: boolean, done: boolean, speed: string, name: string}} Walk
 */

const where = (walk) => (walk.index < 0 ? `Ready: ${walk.total} steps` : `Step ${walk.index + 1} of ${walk.total}`);

/** Which step it is, its title and its caption. */
export function WalkBanner({ walk }) {
  return (
    <>
      <div className="walk-head">
        <span id="walk-pos" className="walk-pos" aria-live="polite">{where(walk)}</span>
        <h3 id="walk-title" className="walk-title">{walk.title}</h3>
      </div>
      <p id="replay-text" className="walk-caption">{walk.text}</p>
    </>
  );
}

/** Back, Next, Play/Pause, the speed and Exit, and at the end, with ``onTry``, a fresh start. */
export function Stepper({ walk, onBack, onNext, onAuto, onExit, onTry, onSpeed }) {
  return (
    <div id="stepper" className="stepper" role="group" aria-label={walk.name}>
      <button id="walk-back" type="button" onClick={onBack} disabled={walk.index < 0 || walk.playing || walk.busy}>Back</button>
      {/* At the end, Next and Play make way for what to do next. */}
      {!walk.done && (
        <>
          <button id="walk-next" type="button" onClick={onNext} disabled={walk.playing || walk.busy}>Next</button>
          {walk.speed !== "step" && (
            <button id="walk-auto" type="button" onClick={onAuto} aria-pressed={walk.playing}>
              {walk.playing ? "Pause" : "Play"}
            </button>
          )}
          <div className="speed" role="radiogroup" aria-label="Speed">
            {SPEEDS.map(([key, text]) => (
              <button key={key} id={`speed-${key}`} type="button" role="radio" aria-checked={walk.speed === key}
                onClick={() => onSpeed(key)}>{text}</button>
            ))}
          </div>
        </>
      )}
      <span className="stepper-gap" />
      {walk.done && onTry && (
        <button id="walk-try" type="button" className="stepper-go primary" onClick={onTry}>Reset and try it yourself</button>
      )}
      <button id="walk-exit" type="button" onClick={onExit}>Back to your game</button>
    </div>
  );
}

export default function MapPanel({
  snap, walk, onBack, onNext, onAuto, onExit, onTry, onSpeed, briefingOpen, drawer, children, walkElsewhere = false,
}) {
  const status = snap ? statusOf(snap) : { text: "Status: …", cls: "" };
  return (
    <section className={"panel plate map-panel" + (walk ? " replaying" : "")} aria-label="Network map">
      <div className="panel-head">
        <Hexagon />
        <h2>Network map</h2>
      </div>
      <div className="map-tools">
        {/* Only the cable states on the map right now. */}
        <div className="legend" aria-label="Cable states on the map">
          {(snap ? presentStates(snap) : []).map((name) => (
            <span key={name} data-state={name}><i className={`sw sw-${name}`} />{name}</span>
          ))}
        </div>
      </div>
      {!walkElsewhere && (
        <div id="replay-banner" className="replay-banner" hidden={!walk}>{walk && <WalkBanner walk={walk} />}</div>
      )}
      <div className={"map-wrap" + (briefingOpen ? " drawer-open" : "")}>
        {children}
        {drawer}
      </div>
      {walk && !walkElsewhere && <Stepper walk={walk} onBack={onBack} onNext={onNext} onAuto={onAuto} onExit={onExit} onTry={onTry} onSpeed={onSpeed} />}
      <div className="map-foot">
        <p id="status-line" className={["status-line", status.cls, status.text.length > 64 && "is-long"].filter(Boolean).join(" ")} aria-live="polite">{status.text}</p>
      </div>
    </section>
  );
}
