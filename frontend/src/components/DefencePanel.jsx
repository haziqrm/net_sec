// Defence panel, under the map: the defence this level is played against. Its name, the
// line about it and the label (prevent, detect or protect) all come from the level. A level
// with several defences has one line for each.
import { Hexagon } from "./PixelIcons.jsx";

/** @param {{defence: ?import("../types").Defence, more?: import("../types").Defence[]}} props */
export default function DefencePanel({ defence, more = [] }) {
  if (!defence) return null;
  return (
    <section id="defence-panel" className="panel plate defence-panel" aria-label="Defence">
      <div className="panel-head">
        <Hexagon />
        <h2>Defence</h2>
      </div>
      {more.length > 0 ? (
        <ul className="defence-list">
          {[defence, ...more].map((d) => (
            <li key={d.name}><h3>{d.name}</h3> <span className="chip">{d.label}</span> <p>{d.line}</p></li>
          ))}
        </ul>
      ) : (<div className="defence-body">
        <h3 id="defence-name">{defence.name}</h3>
        <span id="defence-label" className="chip">{defence.label}</span>
        <p id="defence-line">{defence.line}</p>
      </div>)}
    </section>
  );
}
