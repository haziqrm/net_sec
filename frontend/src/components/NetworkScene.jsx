// The small network on the main menu: two hosts on one cable, a third joined to it, and
// one packet crossing from left to right. Drawn with the map's own icons and cable; it
// is decoration only (hidden from screen readers). The packet stands still in the
// middle when motion is reduced.
import { Cable, Icons } from "../map/NetworkMap.jsx";

const W = 520;
const H = 200;
const BUS = 62; // the cable's height
const HOSTS = [
  { name: "victim", icon: "icon-laptop", x: 86, y: BUS },
  { name: "gateway", icon: "icon-router", x: W - 86, y: BUS },
  { name: "attacker", icon: "icon-hood", x: W / 2, y: 152 },
];

export default function NetworkScene() {
  return (
    <svg id="menu-scene" className="menu-scene" viewBox={`0 0 ${W} ${H}`} aria-hidden="true" focusable="false">
      <Icons />
      {/* the joining cable first, so the main cable runs over its end */}
      <Cable id="scene-drop" a={{ x: W / 2, y: BUS }} b={{ x: W / 2, y: 152 }} state="idle" />
      <Cable id="scene-bus" a={{ x: 86, y: BUS }} b={{ x: W - 86, y: BUS }} state="normal" />
      {HOSTS.map((h) => (
        <g key={h.name} className={`scene-host scene-${h.name}`}>
          <rect x={h.x - 34} y={h.y - 30} width="68" height="60" rx="12" className="scene-plate" />
          <use href={`#${h.icon}`} x={h.x - 20} y={h.y - 20} width="40" height="40" className="node-icon" />
        </g>
      ))}
      <circle className="scene-packet" r="7" cx="0" cy="0" />
    </svg>
  );
}
