// Link panel, joined to the panels above it: how full each limited link is in this tick, as a
// cell for every packet it can carry and in words. Only a level that limits a link has it.
import { whose } from "../format.js";

/** @param {{limits: import("../types").Limit[]|undefined, player: string|undefined}} props */
export default function LinkPanel({ limits, player }) {
  if (!limits) return null;
  // The server's first: it is the one that can be filled.
  const shown = [...limits].sort((a, b) => Number(a.name === player) - Number(b.name === player));
  return (
    <section id="link-panel" className="panel plate link-panel" aria-label="What the links carried this tick">
      <ul>
        {shown.map((l) => (
          <li key={l.name + l.way} id={`link-use-${l.name}`} className={l.used === l.limit ? "is-full" : undefined}>
            <h3>{l.name === player ? "Your" : whose(l.name)} link</h3>
            <span className="link-cells" aria-hidden="true">
              {Array.from({ length: l.limit }, (_, i) => <span key={i} className={i < l.used ? "is-used" : undefined} />)}
            </span>
            <p aria-live="polite">{l.used} of {l.limit} packets this tick{l.lost > 0 && `, ${l.lost} lost`}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
