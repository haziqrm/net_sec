// The interface tour: dims the page, cuts a hole around one part of the screen at a
// time and explains it on a card beside the hole.
//
// The dim is drawn on top of the page and never touches it, so nothing hidden by the
// discovery rules is shown. Clicks outside the hole are blocked, and so are clicks in
// it except on interactive steps, so the tour cannot change the game on its own.
// Keys: Esc skips the tour, Enter or Right goes on, Left goes back, Tab stays inside.
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { Hexagon } from "../components/PixelIcons.jsx";
import { placeCard } from "./place.js";

const PAD = 8; // room between the target and the spotlight's edge
const FOCUSABLE = "button:not([disabled]), input:not([disabled]), [tabindex]:not([tabindex='-1'])";

/** The area covered by every element the selector matches, padded, or null. */
function measure(selector) {
  const els = [...document.querySelectorAll(selector)];
  if (!els.length) return null;
  const rs = els.map((e) => e.getBoundingClientRect());
  const left = Math.min(...rs.map((r) => r.left)) - PAD;
  const top = Math.min(...rs.map((r) => r.top)) - PAD;
  const right = Math.max(...rs.map((r) => r.right)) + PAD;
  const bottom = Math.max(...rs.map((r) => r.bottom)) + PAD;
  return { left, top, width: right - left, height: bottom - top };
}

const same = (a, b) => a && b && ["left", "top", "width", "height"].every((k) => Math.abs(a[k] - b[k]) < 0.5);

/** Follows the target's area every frame, so layout changes (a drawer, the coach card
 * appearing, a resize) move the spotlight with it. Updates only when it changes. */
function useTargetRect(selector) {
  const [rect, setRect] = useState(() => measure(selector));
  useEffect(() => {
    let frame;
    let last = null;
    const tick = () => {
      const r = measure(selector);
      if (!same(r, last)) {
        last = r;
        setRect(r);
      }
      frame = requestAnimationFrame(tick);
    };
    tick();
    return () => cancelAnimationFrame(frame);
  }, [selector]);
  return rect;
}

/**
 * @param {{steps: import("./steps.js").TourStep[],
 *          lastCommand: ?{line: string, n: number}, tipHost: ?string,
 *          onEnd: (how: "completed" | "skipped") => void,
 *          doneLabel?: string,
 *          onEvent?: (e: {type: string, step?: string, index?: number, ms?: number}) => void}} props
 */
export default function Tour({ steps, lastCommand, tipHost, onEnd, onEvent = () => {}, doneLabel = "Start level" }) {
  const [index, setIndex] = useState(0);
  const [met, setMet] = useState(false);
  const [size, setSize] = useState(null);
  const card = useRef(null);
  const nextBtn = useRef(null);
  const stepStart = useRef(performance.now());
  const commandAtStart = useRef(lastCommand ? lastCommand.n : 0);

  const step = steps[index];
  const rect = useTargetRect(step.target);
  const last = index === steps.length - 1;
  const waiting = !!step.wait && !met;

  useEffect(() => { onEvent({ type: "tour_started" }); }, []); // eslint-disable-line react-hooks/exhaustive-deps

  // A new step: reset its wait, focus the card so it is read out and the keys work.
  useEffect(() => {
    setMet(false);
    stepStart.current = performance.now();
    commandAtStart.current = lastCommand ? lastCommand.n : 0;
    card.current?.focus();
  }, [index]); // eslint-disable-line react-hooks/exhaustive-deps

  // Interactive steps finish on their own once the student has done the thing.
  useEffect(() => {
    if (!step.wait || met) return;
    const w = step.wait;
    const ran = w.kind === "command" && lastCommand && lastCommand.n > commandAtStart.current
      && lastCommand.line.trim().split(/\s+/)[0] === w.line;
    const hovered = w.kind === "hover" && !!tipHost;
    if (ran || hovered) setMet(true);
  }, [lastCommand, tipHost, step, met]);
  useEffect(() => {
    if (met && step.wait && step.wait.kind === "command") nextBtn.current?.focus();
  }, [met, step]);

  const leave = useCallback((to) => {
    onEvent({ type: "tour_step", step: step.id, index, ms: Math.round(performance.now() - stepStart.current) });
    if (to === "skip") {
      onEvent({ type: "tour_skipped", step: step.id, index });
      onEnd("skipped");
    } else if (to >= steps.length) {
      onEvent({ type: "tour_completed" });
      onEnd("completed");
    } else {
      setIndex(Math.max(0, to));
    }
  }, [index, step, steps.length, onEnd, onEvent]);

  // Keys, caught before the page sees them.
  useEffect(() => {
    const onKey = (e) => {
      const active = /** @type {HTMLElement} */ (document.activeElement);
      const typing = active && (active.tagName === "INPUT" || active.tagName === "TEXTAREA");
      const onControl = typing || (active && active.tagName === "BUTTON") || (active && active.closest("#map"));
      if (e.key === "Escape") {
        const tip = document.getElementById("map-tip");
        if (tip && !tip.hidden) return; // Esc closes the host details first
        e.preventDefault();
        e.stopPropagation();
        leave("skip");
      } else if (e.key === "Tab") {
        // Keep focus in the card, plus the target itself on an interactive step.
        const targets = step.wait ? [...document.querySelectorAll(step.target)]
          .flatMap((t) => (t.matches(FOCUSABLE) ? [t] : [...t.querySelectorAll(FOCUSABLE)])) : [];
        const inCard = card.current ? [...card.current.querySelectorAll(FOCUSABLE)] : [];
        const ring = [...targets, ...inCard];
        if (!ring.length) return;
        const at = ring.indexOf(active);
        e.preventDefault();
        const next = at < 0 ? (e.shiftKey ? ring.length - 1 : 0) : (at + (e.shiftKey ? -1 : 1) + ring.length) % ring.length;
        ring[next].focus();
      } else if ((e.key === "Enter" || e.key === "ArrowRight") && !onControl) {
        if (waiting) return;
        e.preventDefault();
        leave(index + 1);
      } else if (e.key === "ArrowLeft" && !onControl && index > 0) {
        e.preventDefault();
        leave(index - 1);
      }
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [step, index, waiting, leave]);

  // The card's own size, to place it; measured after each change of text.
  useLayoutEffect(() => {
    if (!card.current) return;
    const r = card.current.getBoundingClientRect();
    if (!size || Math.abs(size.width - r.width) > 0.5 || Math.abs(size.height - r.height) > 0.5) {
      setSize({ width: r.width, height: r.height });
    }
  });

  const vw = window.innerWidth;
  const vh = window.innerHeight;
  const pos = rect && size ? placeCard(rect, size, { width: vw, height: vh }) : null;
  const hole = rect ? `M${rect.left},${rect.top}h${rect.width}v${rect.height}h${-rect.width}z` : "";
  const body = met && step.done ? step.done : step.body;

  return (
    <div id="tour" className="tour" data-step={step.id}>
      <svg className="tour-dim" width={vw} height={vh} aria-hidden="true" focusable="false">
        <path className="tour-shade" d={`M0,0H${vw}V${vh}H0z ${hole}`} fillRule="evenodd" />
        {rect && !step.wait && <path className="tour-block" d={hole} />}
        {rect && (
          <rect id="tour-spot" className="tour-spot" x={rect.left} y={rect.top} width={rect.width} height={rect.height} />
        )}
      </svg>
      <div
        id="tour-card"
        ref={card}
        className="plate tour-card"
        role="dialog"
        aria-modal={step.wait ? "false" : "true"}
        aria-labelledby="tour-title"
        aria-describedby="tour-body"
        tabIndex={-1}
        style={pos ? { left: pos.left, top: pos.top } : { left: 0, top: 0, visibility: "hidden" }}
        data-side={pos ? pos.side : ""}
      >
        <div className="panel-head"><Hexagon /><h2 id="tour-title">{step.title}</h2></div>
        <p id="tour-count" className="tour-count">{index + 1} / {steps.length}</p>
        <p id="tour-body" aria-live="polite">{body}</p>
        {waiting && (
          <button id="tour-skip-step" type="button" className="tour-link" onClick={() => leave(index + 1)}>
            Skip this step
          </button>
        )}
        <div className="tour-actions">
          <button id="tour-skip" type="button" onClick={() => leave("skip")}>Skip tour</button>
          <span className="tour-gap" />
          <button id="tour-back" type="button" disabled={index === 0} onClick={() => leave(index - 1)}>Back</button>
          <button id="tour-next" ref={nextBtn} type="button" className="primary" disabled={waiting}
            onClick={() => leave(index + 1)}>
            {last ? doneLabel : "Next"}
          </button>
        </div>
      </div>
    </div>
  );
}
