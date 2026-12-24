// The scenario card shown before a level the first time it is opened in a session:
// what the situation is, from the level data, and a small drawing of the hosts (icons only,
// no addresses). On the first level of a session it asks whether you want a guide to
// the screen (Show me around, the interface tour) or to start; later levels only have
// Start. A native <dialog>: modal, keeps focus inside, and Esc starts the level.
import { useEffect, useRef } from "react";
import { hostIcon } from "../map/NetworkMap.jsx";
import { Hexagon } from "./PixelIcons.jsx";

const SAFE = "Nothing here touches a real network.";

// The little drawing (viewBox 0 0 300 146): the other hosts along the top, you below.
const TOP = [14, 230]; // where the first and last of them sit

function Scene({ names, snap }) {
  const hosts = names.map((n) => snap.topology.hosts.find((h) => h.name === n)).filter(Boolean);
  const others = hosts.filter((h) => h.id !== snap.player);
  const you = hosts.find((h) => h.id === snap.player);
  if (!hosts.length) return null;
  const spot = (i) => (others.length > 1 ? TOP[0] + (i * (TOP[1] - TOP[0])) / (others.length - 1) : 122);
  const YOU = [others.length > 1 ? (spot(0) + spot(1)) / 2 : 122, 78]; // your cable joins theirs between the first two
  const at = (h) => {
    if (h === you) return YOU;
    const i = others.indexOf(h);
    return [spot(i), 6];
  };
  return (
    <svg className="intro-scene" viewBox="0 0 300 146" aria-hidden="true" focusable="false">
      {others.slice(1).map((h, i) => (
        <path key={h.id} className="intro-cable" d={`M${at(others[i])[0] + 66},30 H${at(h)[0] - 10}`} />
      ))}
      {you && <path className="intro-cable" d={`M${YOU[0] + 28},30 V70`} />}
      {hosts.map((h) => (
        <g key={h.id} className={"intro-host" + (h === you ? " intro-you" : "")}>
          <use href={`#${hostIcon(h.icon)}`} x={at(h)[0]} y={at(h)[1]} width="56" height="42" className="node-icon" />
          <text x={at(h)[0] + 28} y={at(h)[1] + 62} textAnchor="middle">{h === you ? "you" : h.role}</text>
        </g>
      ))}
    </svg>
  );
}

/**
 * @param {{open: boolean, level: any, snap: any, offerTour: boolean, onTour: () => void, onSkip: () => void}} props
 */
export default function IntroCard({ open, level, snap, offerTour, onTour, onSkip }) {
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
      {intro && snap && <Scene names={intro.scene} snap={snap} />}
      <p id="intro-text">{intro ? intro.text : ""}</p>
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
