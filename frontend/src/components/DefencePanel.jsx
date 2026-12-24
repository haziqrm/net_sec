// Defence panel, under the map: the defence this level is played against. Its name, the
// line about it and the label (prevent, detect or protect) all come from the level.
import { Hexagon } from "./PixelIcons.jsx";

/** @param {{defence: ?import("../types").Defence}} props */
export default function DefencePanel({ defence }) {
  if (!defence) return null;
  return (
    <section id="defence-panel" className="panel plate defence-panel" aria-label="Defence">
      <div className="panel-head">
        <Hexagon />
        <h2>Defence</h2>
      </div>
      <div className="defence-body">
        <h3 id="defence-name">{defence.name}</h3>
        <span id="defence-label" className="chip">{defence.label}</span>
        <p id="defence-line">{defence.line}</p>
      </div>
    </section>
  );
}
