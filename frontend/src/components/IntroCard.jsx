// The scenario card shown before a level the first time it is opened in a session:
// three short beats from the level data and a small drawing of the hosts (icons only,
// no addresses). On the first level of a session it asks whether you want a guide to
// the screen (Show me around, the interface tour) or to start; later levels only have
// Start. A native <dialog>: modal, keeps focus inside, and Esc starts the level.
import { useEffect, useRef } from "react";
import { ICON } from "../map/geometry.js";
import { Hexagon } from "./PixelIcons.jsx";

const SAFE = "Nothing here touches a real network.";

// Where each host sits in the little drawing (viewBox 0 0 300 146).
const SPOT = { victim: [30, 6], gateway: [214, 6], attacker: [122, 78] };
const NAME = { victim: "victim", gateway: "gateway", attacker: "you" };

function Scene({ hosts }) {
  const shown = hosts.filter((h) => SPOT[h]);
  if (!shown.length) return null;
  const at = (h) => SPOT[h];
  return (
    <svg className="intro-scene" viewBox="0 0 300 146" aria-hidden="true" focusable="false">
      {shown.includes("victim") && shown.includes("gateway") && (
        <path className="intro-cable" d={`M${at("victim")[0] + 66},30 H${at("gateway")[0] - 10}`} />
      )}
      {shown.includes("attacker") && <path className="intro-cable" d="M150,30 V68" />}
      {shown.map((h) => (
        <g key={h} className={`intro-host intro-${h}`}>
          <use href={`#${ICON[h] || "icon-laptop"}`} x={at(h)[0]} y={at(h)[1]} width="56" height="42" className="node-icon" />
          <text x={at(h)[0] + 28} y={at(h)[1] + 62} textAnchor="middle">{NAME[h]}</text>
        </g>
      ))}
    </svg>
  );
}

/**
 * @param {{open: boolean, level: any, offerTour: boolean, onTour: () => void, onSkip: () => void}} props
 */
export default function IntroCard({ open, level, offerTour, onTour, onSkip }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      dialog.querySelector(offerTour ? "#intro-tour" : "#intro-start")?.focus(); // showModal would pick the first
    }
    if (!open && dialog.open) dialog.close();
  }, [open]); // eslint-disable-line react-hooks/exhaustive-deps

  const intro = level && level.intro;
  return (
    <dialog id="intro-dialog" className="plate confirm intro" ref={ref} aria-labelledby="intro-title"
      onCancel={(e) => { e.preventDefault(); onSkip(); }}>
      <div className="panel-head"><Hexagon /><h2 id="intro-title">{level ? level.title : ""}</h2></div>
      {intro && <Scene hosts={intro.scene} />}
      <ol id="intro-beats" className="intro-beats">
        {(intro ? intro.beats : []).map((b, i) => <li key={i}>{b}</li>)}
      </ol>
      <p className="intro-safe">{SAFE}</p>
      {offerTour && (
        <p id="intro-ask" className="intro-ask">Would you like a quick guide to the screen before you start?</p>
      )}
      <div className="confirm-actions">
        {offerTour ? (
          <>
            <button id="intro-start" type="button" onClick={onSkip}>No, start</button>
            <button id="intro-tour" type="button" className="primary" onClick={onTour}>Yes, show me around</button>
          </>
        ) : (
          <button id="intro-start" type="button" className="primary" onClick={onSkip}>Start</button>
        )}
      </div>
    </dialog>
  );
}
