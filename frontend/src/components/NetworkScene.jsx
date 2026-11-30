// The network on the main menu, telling a short story on a loop (about 9 s): the
// victim's traffic goes to the gateway; the attacker sends the victim a forged reply;
// the victim's traffic now goes to the attacker; then it starts again. Drawn with the
// map's own icons and cables. It is decoration only (hidden from screen readers).
//
// The story's last frame is the drawing's resting state; the animation only runs when
// motion is allowed, so with reduced motion the scene simply shows that last frame.
import { Cable, Icons } from "../map/NetworkMap.jsx";

const W = 560;
const H = 274;
const BUS = 100; // the shared cable's height
const JX = W / 2; // where your cable joins it
const DROP = 206; // your host's height
const VX = 96; // victim
const GX = W - 96; // gateway
const EDGE = 36; // half a plate's width

const HOSTS = [
  { name: "victim", icon: "icon-laptop", label: "victim", x: VX, y: BUS },
  { name: "gateway", icon: "icon-router", label: "gateway", x: GX, y: BUS },
  { name: "attacker", icon: "icon-hood", label: "you", x: JX, y: DROP },
];

const CAPTIONS = ["Normal traffic", "The attacker sends a forged reply", "Traffic goes to the attacker"];

export default function NetworkScene() {
  return (
    <svg id="menu-scene" className="menu-scene" viewBox={`0 0 ${W} ${H}`} aria-hidden="true" focusable="false">
      <Icons />
      {/* the joining cable first, so the shared cable runs over its end */}
      <Cable id="scene-drop" a={{ x: JX, y: BUS }} b={{ x: JX, y: DROP }} state="idle" />
      <Cable id="scene-bus" a={{ x: VX, y: BUS }} b={{ x: GX, y: BUS }} state="normal" />
      {/* how the cables look as the story goes on, faded in and out over the plain ones */}
      <g className="scene-step scene-poisoned"><Cable id="scene-left-p" a={{ x: VX, y: BUS }} b={{ x: JX, y: BUS }} state="poisoned" /></g>
      <g className="scene-step scene-diverted">
        <Cable id="scene-drop-x" a={{ x: JX, y: BUS }} b={{ x: JX, y: DROP }} state="intercepted" />
        <Cable id="scene-left-x" a={{ x: VX, y: BUS }} b={{ x: JX, y: BUS }} state="intercepted" />
        <Cable id="scene-right-x" a={{ x: JX, y: BUS }} b={{ x: GX, y: BUS }} state="bypassed" />
      </g>
      {HOSTS.map((h) => (
        <g key={h.name} className={`scene-host scene-${h.name}`}>
          <rect x={h.x - EDGE} y={h.y - 32} width={EDGE * 2} height="64" rx="12" className="scene-plate" />
          <use href={`#${h.icon}`} x={h.x - 21} y={h.y - 21} width="42" height="42" className="node-icon" />
          <text x={h.x} y={h.y + 54} textAnchor="middle" className="scene-label">{h.label}</text>
        </g>
      ))}
      <circle className="scene-packet scene-normal" r="7" />
      <circle className="scene-packet scene-forged" r="7" />
      <circle className="scene-packet scene-stolen" r="7" />
      {CAPTIONS.map((c, i) => (
        <text key={c} x={W / 2} y="26" textAnchor="middle" className={`scene-caption scene-caption-${i + 1}`}>{c}</text>
      ))}
    </svg>
  );
}
