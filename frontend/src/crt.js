// The CRT screen: a curved picture tube around the whole page, with living contents. The
// layers, from the bottom up:
//
//   #screen   everything the page draws, then the .crt layer (grain, scanlines, the slow
//             refresh bar, flicker). One SVG filter bends all of it at once; while a page
//             changes (transition.js) another one also cuts it into slices that slip
//             sideways, and brightens or dims it.
//   .glass    vignette, inner shadow and a faint highlight, on top and not bent.
//
// The filter bends only the picture: a click still lands where things were before
// bending, so CURVE is kept small. One requestAnimationFrame loop drives everything that
// moves; it stops while the tab is hidden, with reduced motion and with the effects off.
//
// Switches: data-fx on <html> ("on"/"off", the FX button; ?crt=off for one visit) and
// data-motion (prefs.js), under which the picture keeps its curve but stays still.
// @ts-check
import { reducedMotion } from "./prefs.js";

const CURVE = 0.011;        // bulge: the middle of an edge moves in by this share of half the size
const MAP_CELL = 4;         // one map pixel covers this many screen pixels: a full-size map is slow to redraw
const JITTER_PX = 1.2;      // wobble of the map's lines, the icons and the panel borders
const JITTER_HZ = 8;
const JITTER_HZ_SLOW = 3;   // used while frames take too long
const GRAIN_HZ = 13;
const GRAIN_CELL = 3;       // one grain covers this many pixels
const ROLL_S = 9;           // the refresh bar's trip down the screen
const SLIP_PX = [5, 20];    // how far a slice slips sideways
const BANDS = 5;
const SIGNAL = { busy: { speed: 95, period: 32 }, quiet: { speed: 12, period: 34 } }; // map units a second

const root = document.documentElement;
const between = ([lo, hi]) => lo + Math.random() * (hi - lo);

/** @param {string} name @param {Record<string, any>} [attrs] @param {Element[]} [children] */
function svg(name, attrs = {}, children = []) {
  const node = document.createElementNS("http://www.w3.org/2000/svg", name);
  for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, String(v));
  node.append(...children);
  return node;
}

/** Safari does not draw these filters on HTML; there the screen stays flat. */
function canBend() {
  const ua = navigator.userAgent;
  const safari = /AppleWebKit/.test(ua) && !/Chrome|Chromium|Edg/.test(ua);
  return !safari && !!window.CSS && CSS.supports("filter", "url(#x)");
}

/**
 * How far each point looks outwards for its colour: red across, green down, 128 for no
 * shift, growing with the square of the distance from the centre.
 */
function displacementMap(w, h, scale) {
  const canvas = document.createElement("canvas");
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext("2d");
  const image = ctx.createImageData(w, h);
  const px = image.data;
  const cx = w / 2;
  const cy = h / 2;
  let i = 0;
  for (let y = 0; y < h; y++) {
    const v = (y + 0.5 - cy) / cy;
    for (let x = 0; x < w; x++, i += 4) {
      const u = (x + 0.5 - cx) / cx;
      const k = CURVE * (u * u + v * v);
      px[i] = 128 + (k * u * cx * 255) / scale;
      px[i + 1] = 128 + (k * v * cy * 255) / scale;
      px[i + 2] = 128;
      px[i + 3] = 255;
    }
  }
  ctx.putImageData(image, 0, 0);
  return canvas.toDataURL();
}

const FULL = { filterUnits: "objectBoundingBox", x: 0, y: 0, width: 1, height: 1, "color-interpolation-filters": "sRGB" };
const maps = [];    // the feImage of each bending filter
const bends = [];   // and its feDisplacementMap
/** The two tearing filters: the whole screen, and the card open on top of it, if any. */
const torn = [];
let turbulence = null;
let wobble = null;

function addFilters() {
  const bend = (input) => {
    const map = svg("feImage", { x: 0, y: 0, preserveAspectRatio: "none", result: "map" });
    const move = svg("feDisplacementMap", { in: input, in2: "map", xChannelSelector: "R", yChannelSelector: "G" });
    maps.push(map);
    bends.push(move);
    return [map, move];
  };
  const tearing = (id, bent) => {
    const bands = Array.from({ length: BANDS }, (_, n) => svg("feOffset", { in: "SourceGraphic", x: 0, width: "100%", result: `band${n}` }));
    const light = ["R", "G", "B"].map((c) => svg(`feFunc${c}`, { type: "linear", slope: 1 }));
    torn.push({ bands, light, card: !bent });
    return svg("filter", { id, ...FULL }, [
      ...bands,
      svg("feMerge", { result: "cut" }, bands.map((_, n) => svg("feMergeNode", { in: `band${n}` }))),
      svg("feComponentTransfer", { in: "cut", result: "lit" }, light),
      ...(bent ? bend("lit") : []),
    ]);
  };
  turbulence = svg("feTurbulence", { type: "fractalNoise", baseFrequency: "0.035 0.09", numOctaves: 1, seed: 1, result: "noise" });
  wobble = svg("feDisplacementMap", { in: "SourceGraphic", in2: "noise", scale: 0, xChannelSelector: "R", yChannelSelector: "G", result: "drawn" });

  document.body.append(svg("svg", { class: "crt-filters", "aria-hidden": "true" }, [
    svg("filter", { id: "crt-curve", ...FULL }, bend("SourceGraphic")),
    tearing("crt-tear", true),
    tearing("crt-tear-card", false),
    // Lines, icons and borders: a wobble, and a glow in the drawing's own colour.
    svg("filter", { id: "crt-line", x: "-15%", y: "-15%", width: "130%", height: "130%", "color-interpolation-filters": "sRGB" }, [
      turbulence,
      wobble,
      svg("feGaussianBlur", { in: "drawn", stdDeviation: 4, result: "glow" }),
      svg("feComponentTransfer", { in: "glow", result: "soft" }, [svg("feFuncA", { type: "linear", slope: 0.7 })]),
      svg("feMerge", {}, [svg("feMergeNode", { in: "soft" }), svg("feMergeNode", { in: "drawn" })]),
    ]),
  ]));
}

/** Rebuild the displacement map for the window's size. */
function fitCurve() {
  const w = window.innerWidth;
  const h = window.innerHeight;
  if (!w || !h) return;
  const scale = 2.2 * CURVE * Math.max(w, h); // a little over twice the largest shift, at the corners
  const url = displacementMap(Math.ceil(w / MAP_CELL), Math.ceil(h / MAP_CELL), scale / MAP_CELL);
  for (const map of maps) {
    map.setAttribute("width", String(w));
    map.setAttribute("height", String(h));
    map.setAttribute("href", url);
  }
  for (const move of bends) move.setAttribute("scale", String(scale));
}

// ----- the layers inside the screen ------------------------------------------------

/** @type {Record<string, HTMLElement>} */
const layer = {};
/** @type {ImageData[]} */
let grains = [];

function addLayers() {
  const add = (parent, name, tag = "div") => {
    const node = document.createElement(tag);
    node.className = name;
    node.setAttribute("aria-hidden", "true");
    parent.append(node);
    return node;
  };
  const crt = add(document.getElementById("screen"), "crt");
  layer.grain = add(crt, "crt-grain", "canvas");
  add(crt, "crt-lines");
  layer.roll = add(crt, "crt-roll");
  layer.sweep = add(crt, "crt-sweep");
  layer.flicker = add(crt, "crt-flicker");
  add(document.body, "glass");
}

/** A few pictures of noise, drawn in turn. */
function fitGrain() {
  const canvas = /** @type {HTMLCanvasElement} */ (layer.grain);
  canvas.width = Math.ceil(window.innerWidth / GRAIN_CELL);
  canvas.height = Math.ceil(window.innerHeight / GRAIN_CELL);
  grains = Array.from({ length: 6 }, () => {
    const image = new ImageData(canvas.width, canvas.height);
    const px = new Uint32Array(image.data.buffer);
    for (let i = 0; i < px.length; i++) px[i] = 0xff000000 | (((Math.random() * 256) | 0) * 0x010101);
    return image;
  });
  drawGrain(0);
}

function drawGrain(n) {
  const canvas = /** @type {HTMLCanvasElement} */ (layer.grain);
  canvas.getContext("2d").putImageData(grains[n % grains.length], 0, 0);
}

// ----- movement --------------------------------------------------------------------

let frame = 0;         // the pending animation frame, 0 when stopped
let last = 0;
let pace = 16;         // a running average of the time between frames
let nextJitter = 0;
let nextGrain = 0;
let grainNo = 0;

// ----- tearing, for a change of page (transition.js) -----------------------------------

/** Where the picture is cut, as shares of its height, and how far each band slips. */
let cuts = [0, 1];
let slips = [0];

/** Cut the picture somewhere else: 3 to 5 of the bands slip, each its own way. */
export function newTear() {
  const inner = Array.from({ length: BANDS - 1 }, (_, i) => (i + 0.6 + Math.random() * 0.8) / BANDS);
  cuts = [0, ...inner, 1];
  const still = new Set(Array.from({ length: Math.floor(Math.random() * 3) }, () => Math.floor(Math.random() * BANDS)));
  slips = Array.from({ length: BANDS }, (_, i) => (still.has(i) ? 0 : between(SLIP_PX) * (Math.random() < 0.5 ? -1 : 1)));
}

/** Whether the picture can tear; otherwise pages change with a plain fade. */
export const canTear = () => root.getAttribute("data-fx") === "on" && root.hasAttribute("data-curve") && !reducedMotion();

/**
 * Draw one frame of tearing.
 * @param {{shift?: number, roll?: number, light?: number, grain?: number, line?: number}} f
 *   share of the full slip, how far down the picture sits (share of its height),
 *   brightness (1 is normal), grain opacity, and where the bright line is (0 top, 1 bottom)
 */
export function tear({ shift = 0, roll = 0, light = 1, grain, line }) {
  for (const { bands, light: funcs, card } of torn) {
    const h = card ? document.querySelector("dialog[open]")?.clientHeight : window.innerHeight;
    if (!h) continue;
    bands.forEach((band, i) => {
      const top = Math.round((cuts[i] ?? 1) * h);
      band.setAttribute("y", String(top));
      band.setAttribute("height", String(Math.round((cuts[i + 1] ?? 1) * h) - top + (i === BANDS - 1 ? 4 : 0)));
      band.setAttribute("dx", (shift * (slips[i] || 0)).toFixed(1));
      band.setAttribute("dy", (roll * h).toFixed(1));
    });
    for (const func of funcs) func.setAttribute("slope", light.toFixed(3));
  }
  if (grain !== undefined) {
    layer.grain.style.opacity = grain.toFixed(3);
    drawGrain(++grainNo);
  }
  layer.sweep.style.opacity = line === undefined ? "0" : "1";
  layer.sweep.style.transform = `translateY(${((line || 0) * 100).toFixed(1)}vh)`;
  root.setAttribute("data-tear", "");
}

export function clearTear() {
  root.removeAttribute("data-tear");
  layer.grain.style.opacity = "";
  layer.sweep.style.opacity = "0";
}

function tick(now) {
  frame = requestAnimationFrame(tick);
  if (last) pace += (Math.min(100, now - last) - pace) * 0.05;
  last = now;

  if (now >= nextJitter) {
    turbulence.setAttribute("seed", String(1 + ((Math.random() * 999) | 0)));
    nextJitter = now + 1000 / (pace > 21 ? JITTER_HZ_SLOW : JITTER_HZ);
  }
  if (now >= nextGrain) {
    drawGrain(++grainNo);
    layer.flicker.style.opacity = (Math.random() * 0.03).toFixed(3); // brightness 0.97 to 1
    nextGrain = now + 1000 / GRAIN_HZ;
  }
  layer.roll.style.transform = `translateY(${(((now / 1000 / ROLL_S) % 1) * 125 - 20).toFixed(2)}vh)`;
  for (const line of document.querySelectorAll("#map .signal")) {
    const { speed, period } = SIGNAL[line.getAttribute("data-flow")];
    const along = (now / 1000) * speed - Number(line.getAttribute("data-from"));
    line.setAttribute("stroke-dashoffset", (-(along % period)).toFixed(1));
  }
}

/** Tear once with nothing shifted, or the first change of page drops frames. */
function warmUp() {
  if (!canTear()) return;
  newTear();
  tear({});
  requestAnimationFrame(() => requestAnimationFrame(() => {
    if (!root.hasAttribute("data-changing")) clearTear();
  }));
}

/** Start or stop the loop to match the switches and whether the tab is showing. */
function settle() {
  const move = root.getAttribute("data-fx") === "on" && !reducedMotion() && !document.hidden;
  wobble.setAttribute("scale", String(move ? JITTER_PX * 2 : 0)); // noise only reaches about half way
  if (move && !frame) {
    last = 0;
    frame = requestAnimationFrame(tick);
  } else if (!move && frame) {
    cancelAnimationFrame(frame);
    frame = 0;
    layer.flicker.style.opacity = "0";
  }
}

export function setupCrt() {
  if (new URLSearchParams(window.location.search).get("crt") === "off") root.setAttribute("data-fx", "off");
  addFilters();
  addLayers();
  const fit = () => {
    if (canBend()) fitCurve();
    fitGrain();
  };
  if (canBend()) root.setAttribute("data-curve", "");
  fit();
  let resizing = 0;
  window.addEventListener("resize", () => {
    clearTimeout(resizing);
    resizing = window.setTimeout(fit, 120);
  });
  warmUp();
  document.addEventListener("visibilitychange", settle);
  new MutationObserver(settle).observe(root, { attributes: true, attributeFilter: ["data-fx", "data-motion"] });
  settle();
}
