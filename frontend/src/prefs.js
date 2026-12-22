// Settings kept in this browser (localStorage): theme, motion, screen effects and the
// worked example's starting speed. Progress and the introduction are per session (see progress.js and
// tour/firstRun.js).
//
// Theme and motion are applied as attributes on <html>, data-theme ("light"/"dark") and
// data-motion ("reduce"/"full"), always resolved: "system" follows the operating
// system's setting and follows it live if it changes. The inline script in index.html
// sets both before the first paint; the CSS reads only the attributes, so an explicit
// choice here wins over the system setting.
// @ts-check

const root = () => document.documentElement;

/** @param {string} key @param {string[]} allowed @param {string} fallback */
function read(key, allowed, fallback) {
  try {
    const v = window.localStorage.getItem(key);
    return v !== null && allowed.includes(v) ? v : fallback;
  } catch {
    return fallback;
  }
}

/** @param {string} key @param {?string} value null removes it */
function write(key, value) {
  try {
    if (value === null) window.localStorage.removeItem(key);
    else window.localStorage.setItem(key, value);
  } catch {
    // storage blocked: the choice lasts for this page only
  }
}

const media = (q) => !!window.matchMedia && window.matchMedia(q).matches;

// ----- theme ---------------------------------------------------------------------

/** @returns {"system"|"light"|"dark"} */
export const themeChoice = () => /** @type {any} */ (read("theme", ["light", "dark"], "system"));

export function applyTheme() {
  const c = themeChoice();
  root().setAttribute("data-theme", c === "system" ? (media("(prefers-color-scheme: light)") ? "light" : "dark") : c);
}

/** @param {"system"|"light"|"dark"} choice */
export function setTheme(choice) {
  write("theme", choice === "system" ? null : choice);
  applyTheme();
}

// ----- motion --------------------------------------------------------------------

/** @returns {"system"|"reduce"|"full"} */
export const motionChoice = () => /** @type {any} */ (read("motion", ["reduce", "full"], "system"));

export const systemReducesMotion = () => media("(prefers-reduced-motion: reduce)");

export function applyMotion() {
  const c = motionChoice();
  root().setAttribute("data-motion", c === "system" ? (systemReducesMotion() ? "reduce" : "full") : c);
}

/** @param {"system"|"reduce"|"full"} choice */
export function setMotion(choice) {
  write("motion", choice === "system" ? null : choice);
  applyMotion();
}

/** Whether the page should keep still: the explicit choice, else the system's. */
export const reducedMotion = () => root().getAttribute("data-motion") === "reduce";

// ----- screen effects --------------------------------------------------------------

/** Whether the CRT effects are on: data-fx on <html>, read by crt.css and crt.js. */
export const fxOn = () => root().getAttribute("data-fx") !== "off";

/** @param {boolean} on */
export function setFx(on) {
  write("fx", on ? null : "off");
  root().setAttribute("data-fx", on ? "on" : "off");
}

// ----- worked example speed --------------------------------------------------------

/** @returns {"slow"|"normal"|"step"} */
export const exampleSpeed = () => /** @type {any} */ (read("example-speed", ["slow", "normal", "step"], "slow"));

/** @param {"slow"|"normal"|"step"} speed */
export const setExampleSpeed = (speed) => write("example-speed", speed === "slow" ? null : speed);

// Follow the system live while the choice is "system".
let listening = false;
export function followSystem() {
  if (listening || !window.matchMedia) return;
  listening = true;
  window.matchMedia("(prefers-color-scheme: light)").addEventListener("change", applyTheme);
  window.matchMedia("(prefers-reduced-motion: reduce)").addEventListener("change", applyMotion);
}
