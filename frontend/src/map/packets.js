// Packet animation. Imperative on purpose: dots are added to the packets layer,
// moved with requestAnimationFrame, and removed, without any React state updates per
// frame. React never renders children into that layer, so it leaves these alone.
//
// A packet is a dot with a soft glow (a blurred halo) and a short trail of fading
// ghost dots behind it; when it lands, a ring spreads out from where it arrived.
// With reduced motion nothing travels: the glowing dot is shown at its destination
// for a moment, with no trail and no ring, and then the outcome mark appears.
// @ts-check
import { shortMacs } from "../format.js";
import { MARK_PATHS } from "../components/Mark.jsx";
import { BUS_Y, NODE_H, NODE_W } from "./geometry.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const TRAVEL_MS = 1000;
const MARK_MS = 700;
const STILL_MS = 450; // reduced motion: how long the dot is shown at its destination
const RING_MS = 420;
// Packets start and land this far out along the cable from a plate's edge, and the
// arrival ring never grows past it, so neither covers a host's name or addresses.
const LAND = 30;
const RING_GROWTH = LAND - 12; // ring radius goes from 11 to 29, short of the plate
const TRAIL = 4; // ghost dots behind a moving packet
const TRAIL_GAP = 0.09; // how far behind each ghost is, as a share of the trip
// The outcome under the host: a drawn tick or cross (not a text glyph) and a word.
const OUTCOME_MARK = {
  accepted: { text: "accepted", cls: "mark-ok", glyph: "tick" },
  delivered: { text: "delivered", cls: "mark-ok", glyph: "tick" },
  rejected: { text: "rejected", cls: "mark-bad", glyph: "cross" },
  ignored: { text: "ignored", cls: "mark-bad", glyph: "cross" },
  intercepted: { text: "captured (not forwarded)", cls: "mark-captured" },
};
const GLYPH = 20; // size of the drawn tick or cross, in map units
const GLYPH_GAP = 6;

/** @param {string} tag @param {Record<string, string|number>} [attrs] @param {string} [text] */
function svg(tag, attrs, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, String(v));
  if (text !== undefined) node.textContent = text;
  return node;
}

function reducedMotion() {
  return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
}

/** Resolves after ``ms`` even if animation frames are paused (e.g. a hidden tab). */
function tween(ms, onFrame) {
  return new Promise((resolve) => {
    let done = false;
    const start = performance.now();
    const finish = () => {
      if (done) return;
      done = true;
      onFrame(1);
      resolve(undefined);
    };
    const frame = (now) => {
      if (done) return;
      const t = Math.min(1, (now - start) / ms);
      onFrame(t);
      if (t < 1) requestAnimationFrame(frame);
      else finish();
    };
    requestAnimationFrame(frame);
    setTimeout(finish, ms + 250);
  });
}

const wait = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const ease = (t) => (t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2);

/** A point ``k`` (0..1) of the way along a polyline. */
function along(points, k) {
  const seg = [];
  let total = 0;
  for (let i = 1; i < points.length; i++) {
    const len = Math.hypot(points[i].x - points[i - 1].x, points[i].y - points[i - 1].y);
    seg.push(len);
    total += len;
  }
  let d = k * total;
  for (let i = 0; i < seg.length; i++) {
    if (d <= seg[i] || i === seg.length - 1) {
      const f = seg[i] ? Math.min(1, d / seg[i]) : 1;
      const a = points[i];
      const b = points[i + 1];
      return { x: a.x + (b.x - a.x) * f, y: a.y + (b.y - a.y) * f };
    }
    d -= seg[i];
  }
  return points[points.length - 1];
}

/** A point LAND units out from where ``name``'s cable meets its plate, towards the junction. */
function landing(geo, name) {
  const p = geo.port[name];
  const dx = geo.junction.x - p.x;
  const dy = geo.junction.y - p.y;
  const len = Math.hypot(dx, dy) || 1;
  const k = Math.min(LAND, len / 2) / len;
  return { x: p.x + dx * k, y: p.y + dy * k };
}

/** Where an outcome mark goes: beside the host, clear of its plate and its ARP card. */
function markSpot(geo, name) {
  const p = geo.pos[name];
  if (name === "attacker") return { x: p.x - NODE_W / 2 - 14, y: p.y + 8, anchor: "end" };
  return { x: p.x, y: p.y + NODE_H / 2 + 30, anchor: "middle" };
}

/**
 * @typedef {{speed?: number, label?: string}} AnimateOptions
 * ``speed`` scales every duration (0.5 is half speed); ``label`` replaces the
 * packet's own label (the worked example says what the packet means).
 */

/**
 * Move one packet along the cables, then show its outcome.
 * @param {SVGGElement} layer
 * @param {import("./geometry.js").Geometry} geo
 * @param {import("../types").Animation} anim
 * @param {AnimateOptions} [opts]
 */
async function animatePacket(layer, geo, anim, opts = {}) {
  const slow = 1 / (opts.speed || 1);
  if (!layer || !geo || !geo.port[anim.from] || !geo.port[anim.to]) return;
  const path = [landing(geo, anim.from), geo.junction, landing(geo, anim.to)];

  const still = reducedMotion();
  const start = still ? path[path.length - 1] : path[0];
  const at = (node, p) => {
    node.setAttribute("cx", String(p.x));
    node.setAttribute("cy", String(p.y));
  };

  const g = svg("g", { class: `packet packet-${anim.kind}` });
  const ghosts = [];
  if (!still) {
    for (let i = TRAIL; i >= 1; i--) {
      const ghost = svg("circle", {
        r: 11 - i * 1.6, cx: start.x, cy: start.y, class: "packet-ghost",
        "fill-opacity": (0.55 * (1 - i / (TRAIL + 1))).toFixed(2),
      });
      ghosts.unshift(ghost); // ghosts[0] is the nearest one
      g.appendChild(ghost);
    }
  }
  const halo = svg("circle", { r: 20, cx: start.x, cy: start.y, class: "packet-halo" });
  const dot = svg("circle", { r: 11, cx: start.x, cy: start.y, class: "packet-dot" });
  // The label rides above the bus on a small plate, kept in the gap between the
  // victim's and the gateway's plates so it never covers a host's name.
  const labelBg = svg("rect", { class: "packet-label-bg", rx: 6, height: 30 });
  const label = svg("text", { class: "packet-label", "text-anchor": "middle" }, opts.label || shortMacs(anim.label));
  g.append(halo, dot, labelBg, label);
  layer.appendChild(g);
  const width = label.getComputedTextLength() + 16;
  const busEnds = Object.entries(geo.port).filter(([n]) => n !== "attacker").map(([, q]) => q.x);
  const lo = Math.min(...busEnds) + width / 2 + 8;
  const hi = Math.max(...busEnds) - width / 2 - 8;
  labelBg.setAttribute("width", String(width));
  const place = (p) => {
    at(halo, p);
    at(dot, p);
    const x = lo <= hi ? Math.min(hi, Math.max(lo, p.x)) : (lo + hi) / 2;
    const y = Math.min(p.y, BUS_Y) - 26;
    label.setAttribute("x", String(x));
    label.setAttribute("y", String(y));
    labelBg.setAttribute("x", String(x - width / 2));
    labelBg.setAttribute("y", String(y - 22));
  };
  place(start);

  if (still) {
    await wait(STILL_MS * slow);
  } else {
    await tween(TRAVEL_MS * slow, (t) => {
      const k = ease(t);
      place(along(path, k));
      // Each ghost trails a little further behind; they all catch up on arrival.
      const spread = 1 - t * t * t; // full length most of the way, closing up at the end
      ghosts.forEach((ghost, i) => at(ghost, along(path, Math.max(0, k - (i + 1) * TRAIL_GAP * spread))));
    });
  }
  g.remove();

  if (!still) arrivalRing(layer, path[path.length - 1], anim.kind, slow);

  const mark = OUTCOME_MARK[anim.outcome];
  if (mark) {
    const s = markSpot(geo, anim.to);
    const m = svg("g", { class: `packet-mark ${mark.cls}` });
    layer.appendChild(m);
    if (mark.glyph) {
      // The drawn mark, then the word, laid out together around the anchor point.
      const text = svg("text", { y: s.y, "text-anchor": "start" }, mark.text);
      m.appendChild(text);
      const total = GLYPH + GLYPH_GAP + text.getComputedTextLength();
      const left = s.anchor === "end" ? s.x - total : s.anchor === "middle" ? s.x - total / 2 : s.x;
      text.setAttribute("x", String(left + GLYPH + GLYPH_GAP));
      const at = `translate(${left} ${s.y - GLYPH + 3}) scale(${GLYPH / 24})`;
      m.insertBefore(svg("path", { d: MARK_PATHS[mark.glyph], transform: at, class: "mark-glyph-halo" }), text);
      m.insertBefore(svg("path", { d: MARK_PATHS[mark.glyph], transform: at, class: "mark-glyph" }), text);
    } else {
      // Long marks go on two lines: "captured" / "(not forwarded)".
      const text = svg("text", { x: s.x, y: s.y, "text-anchor": s.anchor });
      mark.text.split(/ (?=\()/).forEach((part, i) => {
        text.appendChild(svg("tspan", { x: s.x, dy: i ? 26 : 0 }, part));
      });
      m.appendChild(text);
    }
    await wait(MARK_MS * slow);
    m.remove();
  }
}

/** A ring that spreads out and fades where a packet lands. Not awaited. */
function arrivalRing(layer, p, kind, slow = 1) {
  const ring = svg("circle", { r: 11, cx: p.x, cy: p.y, class: `packet-ring packet-ring-${kind}` });
  layer.appendChild(ring);
  tween(RING_MS * slow, (t) => {
    ring.setAttribute("r", String(11 + RING_GROWTH * t));
    ring.setAttribute("stroke-opacity", (1 - t).toFixed(2));
  }).then(() => ring.remove());
}

/**
 * Play animations one after another; resolves when the last one has finished.
 * @param {AnimateOptions} [opts]
 */
export async function animatePackets(layer, geo, animations, opts = {}) {
  for (const anim of animations || []) await animatePacket(layer, geo, anim, opts);
}
