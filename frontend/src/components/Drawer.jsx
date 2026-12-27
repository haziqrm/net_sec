// Briefing drawer: slides over the left of the map (the map moves aside while it is open).
import Mark from "./Mark.jsx";
import { Hexagon } from "./PixelIcons.jsx";

export default function Drawer({ open, level, goal, onClose, onTour, tourDisabled }) {
  return (
    <aside id="briefing-drawer" className={"drawer" + (open ? "" : " closed")} aria-label="Briefing">
      <div className="drawer-head panel-head">
        <Hexagon />
        <h2>Briefing</h2>
        <button id="briefing-close" type="button" className="drawer-close" aria-label="Close briefing" onClick={onClose}>
          Close
        </button>
      </div>
      <div className="drawer-body">
        <div id="briefing">
          {level && <p>{level.intro.text}</p>}
          {level && level.briefing && <p>{level.briefing}</p>}
        </div>
        <h2>Goal</h2>
        <p id="goal-text">{level ? level.goal_text : ""}</p>
        <ul id="goal-steps" className="goal-steps">
          {(goal ? goal.steps : []).map((s, i) => (
            <li key={i} className={s.met ? "met" : ""}><Mark name={s.met ? "tick" : "open"} className="goal-mark" />{s.text}</li>
          ))}
        </ul>
        {onTour && (
          <button id="tour-again" type="button" className="tour-link drawer-tour" onClick={onTour} disabled={tourDisabled}>
            Show the tour again
          </button>
        )}
      </div>
    </aside>
  );
}
