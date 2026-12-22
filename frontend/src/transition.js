// The change between pages and views: the picture tears and dims, the content is swapped
// at the darkest frame, and the new page rolls to rest (crt.js draws it, inside the curved
// screen). With reduced motion, the effects off or a flat screen it is a short plain fade.
//
// Only one runs at a time, and clicks are ignored until it is over.
// @ts-check
import { flushSync } from "react-dom";
import { canTear, clearTear, newTear, tear } from "./crt.js";

const OUT_MS = 150;
const IN_MS = 220;
const FADE_MS = 60; // each way: about 150 ms in all with the frames around it
const FLICKER_MS = 100;
const DARK = 0.1;   // brightness at the swap

const root = document.documentElement;
let busy = false;

/** Call ``draw(0..1)`` every frame for ``ms``. The timer ends it if frames stop (hidden tab). */
function play(ms, draw) {
  return new Promise((resolve) => {
    let start = 0;
    let over = false;
    const end = () => {
      if (over) return;
      over = true;
      clearTimeout(timer);
      resolve(undefined);
    };
    const timer = setTimeout(end, ms + 250);
    const step = (now) => {
      if (over) return;
      start = start || now;
      const t = Math.min(1, (now - start) / ms);
      draw(t);
      if (t < 1) requestAnimationFrame(step);
      else end();
    };
    requestAnimationFrame(step);
  });
}

const mix = (a, b, t) => a + (b - a) * Math.min(1, Math.max(0, t));

async function glitchThrough(swap) {
  newTear();
  let again = false;
  await play(OUT_MS, (t) => {
    if (t > 0.5 && !again) { again = true; newTear(); } // the slices jump twice
    tear({
      shift: mix(0.5, 1, t * 2),
      light: t < 0.3 ? mix(1, 1.8, t / 0.3) : mix(1.8, DARK, (t - 0.3) / 0.7),
      grain: mix(0.08, 0.35, t),
      line: t,
    });
  });
  swap();
  newTear();
  await play(IN_MS, (t) => {
    const left = (1 - t) ** 3;
    tear({
      shift: 0.6 * left,
      roll: 0.035 * left,
      light: t < 0.25 ? mix(DARK, 1.45, t / 0.25) : mix(1.45, 1, (t - 0.25) / 0.75),
      grain: mix(0.35, 0.05, t),
    });
  });
  clearTear();
}

async function fadeThrough(swap) {
  const show = (opacity) => {
    for (const e of document.querySelectorAll("#root, dialog[open]")) /** @type {HTMLElement} */ (e).style.opacity = opacity;
  };
  await play(FADE_MS, (t) => show(String(1 - t)));
  swap();
  await play(FADE_MS, (t) => show(String(t)));
  show("");
}

/**
 * Change page or view: ``swap`` makes the change. While another change is running a new
 * one is dropped, unless it ``must`` happen (the address has already changed, say); then
 * it is made at once, without a second transition.
 * @param {() => void} swap
 * @param {{must?: boolean}} [opts]
 */
export async function changeView(swap, { must = false } = {}) {
  if (busy) {
    if (must) swap();
    return;
  }
  if (document.hidden) {
    swap();
    return;
  }
  busy = true;
  root.setAttribute("data-changing", "");
  const now = () => flushSync(swap); // the new content is in the page before the next frame
  try {
    await (canTear() ? glitchThrough(now) : fadeThrough(now));
  } finally {
    busy = false;
    root.removeAttribute("data-changing");
  }
}

/** A much smaller blink, for Reset. */
export async function flicker() {
  if (busy || !canTear()) return;
  await play(FLICKER_MS, (t) => { if (!busy) tear({ light: t < 0.5 ? 0.7 : mix(1.2, 1, (t - 0.5) * 2) }); });
  if (!busy) clearTear();
}

// Clicks during a change do nothing (Enter and Space on a button or link are clicks too).
window.addEventListener("click", (e) => {
  if (!busy) return;
  e.preventDefault();
  e.stopImmediatePropagation();
}, true);
