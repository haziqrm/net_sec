// The scenario card shown before the level on a first visit: three short beats from
// the level data, a small drawing of the hosts (icons only, no addresses) and the
// choice between a tour of the interface and going straight to the level.
// A native <dialog>: modal, keeps focus inside, and Esc skips.
import { useEffect, useRef } from "react";
import { ICON } from "../map/geometry.js";

const SAFE = "Nothing here touches a real network.";

// Where each host sits in the little drawing (viewBox 0 0 300 120).
const SPOT = { victim: [40, 18], gateway: [220, 18], attacker: [130, 70] };
const NAME = { victim: "victim", gateway: "gateway", attacker: "you" };

function Scene({ hosts }) {
  const shown = hosts.filter((h) => SPOT[h]);
  if (!shown.length) return null;
  const at = (h) => SPOT[h];
  return (
    <svg className="intro-scene" viewBox="0 0 300 120" aria-hidden="true" focusable="false">
      {shown.includes("victim") && shown.includes("gateway") && (
        <path className="intro-cable" d={`M${at("victim")[0] + 40},38 H${at("gateway")[0]}`} />
      )}
      {shown.includes("attacker") && <path className="intro-cable" d="M150,38 V70" />}
      {shown.map((h) => (
        <g key={h} className={`intro-host intro-${h}`}>
          <use href={`#${ICON[h] || "icon-laptop"}`} x={at(h)[0]} y={at(h)[1]} width="40" height="40" className="node-icon" />
          <text x={at(h)[0] + 20} y={at(h)[1] + 50} textAnchor="middle">{NAME[h]}</text>
        </g>
      ))}
    </svg>
  );
}

/**
 * @param {{open: boolean, level: any, onTour: () => void, onSkip: () => void}} props
 */
export default function IntroCard({ open, level, onTour, onSkip }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      dialog.querySelector("#intro-tour")?.focus(); // showModal would pick the first button
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);

  const intro = level && level.intro;
  return (
    <dialog id="intro-dialog" className="plate confirm intro" ref={ref} aria-labelledby="intro-title"
      onCancel={(e) => { e.preventDefault(); onSkip(); }}>
      <h2 id="intro-title">{level ? level.title : ""}</h2>
      {intro && <Scene hosts={intro.scene} />}
      <ol id="intro-beats" className="intro-beats">
        {(intro ? intro.beats : []).map((b, i) => <li key={i}>{b}</li>)}
      </ol>
      <p className="intro-safe">{SAFE}</p>
      <div className="confirm-actions">
        <button id="intro-skip" type="button" onClick={onSkip}>Skip</button>
        <button id="intro-tour" type="button" className="primary" onClick={onTour}>Show me around</button>
      </div>
    </dialog>
  );
}
