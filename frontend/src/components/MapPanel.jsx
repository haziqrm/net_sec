// Map panel: header, replay banner, the map (with the briefing
// drawer over its left side), then the status line and a legend of the cable
// states currently shown.
import { presentStates, statusOf } from "../format.js";

export default function MapPanel({ snap, replay, onBack, briefingOpen, drawer, children }) {
  const status = snap ? statusOf(snap) : { text: "Status: …", cls: "" };
  return (
    <section className={"panel plate map-panel" + (replay.on ? " replaying" : "")} aria-label="Network map">
      <div className="panel-head">
        <h2>Network</h2>
      </div>
      <div id="replay-banner" className="replay-banner" hidden={!replay.on}>
        <div>
          <strong>Replay: defended network.</strong> <span id="replay-text">{replay.text}</span>
        </div>
        <button id="replay-back" type="button" onClick={onBack}>Back to your game</button>
      </div>
      <div className={"map-wrap" + (briefingOpen ? " drawer-open" : "")}>
        {children}
        {drawer}
      </div>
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
