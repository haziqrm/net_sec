// Packet animation. Imperative on purpose: squares are added to the packets layer,
// moved with requestAnimationFrame, and removed, without any React state updates per
// frame. React never renders children into that layer, so it leaves these alone.
//
// A packet is a square with two smaller, fainter squares behind it: white for normal
// traffic, green when it is part of the attack. When it lands, a square outline spreads
// out from where it arrived. A rejected packet leaves a red cross in a box on the cable
// where it was stopped, and one that found a link full three filled cells there. With reduced motion nothing travels: the square is shown at its
// destination for a moment, with no trail and no outline, and then the mark appears.
// @ts-check
import { reducedMotion } from "../prefs.js";
import { shortMacs } from "../format.js";
import { MARK_PATHS } from "../components/Mark.jsx";
import { NODE_H, NODE_W, low } from "./geometry.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const TRAVEL_MS = 1000;
const QUICK_MS = 600; // pings, TCP handshakes and ARP questions and answers: several in a row
const MARK_MS = 700;
const STILL_MS = 450; // reduced motion: how long the dot is shown at its destination
const RING_MS = 420;
const SIZE = 18.75; // a packet's side
// Packets start and land this far in from the end of a host's cable, so neither they nor
// the arrival outline cover a host's name or addresses.
const LAND = 10;
const RING_GROWTH = 24; // how much wider the arrival outline gets
const TRAIL = [{ size: 15, opacity: 0.6 }, { size: 9.4, opacity: 0.35 }]; // nearest first
const TRAIL_GAP = 0.09; // how far behind each trailing square is, as a share of the trip
const BLOCKED = 25.3; // side of the blocked-reply marker
// The outcome under the host: a drawn tick or cross (not a text glyph) and a word. What a
// defence ``stopped`` also gets a boxed cross on the cable, and what a full link lost a box of
// filled cells: ``onCable`` is the drawing there.
const LOST = { text: "link full", cls: "mark-lost", glyph: "full", onCable: true };
const OUTCOME_MARK = {
  accepted: { text: "accepted", cls: "mark-ok", glyph: "tick" },
  delivered: { text: "delivered", cls: "mark-ok", glyph: "tick" },
  rejected: { text: "rejected", cls: "mark-bad", glyph: "cross", stopped: true },
  ignored: { text: "ignored", cls: "mark-bad", glyph: "cross" },
  intercepted: { text: "captured", cls: "mark-captured" },
  kept: { text: "captured, dropped", cls: "mark-captured" },
  lost: LOST,
};
/** The same for TCP packets. Any other outcome has no mark. */
const TCP_MARK = {
  dropped: { text: "dropped", cls: "mark-bad", glyph: "cross" },
  blocked: { text: "blocked", cls: "mark-bad", glyph: "cross", stopped: true },
  refused: { text: "refused", cls: "mark-bad", glyph: "cross" },
  connected: { text: "connected", cls: "mark-ok", glyph: "tick" },
  lost: LOST,
};
/** What a forged reply can come to, and traffic that ended up with the attacker. */
const ATTACK = new Set(["accepted", "rejected", "ignored", "intercepted", "kept", "forwarded"]);
const GLYPH = 18; // size of the drawn tick or cross, in map units
const GLYPH_GAP = 6;

/** @param {string} tag @param {Record<string, string|number>} [attrs] @param {string} [text] */
function svg(tag, attrs, text) {
  const node = document.createElementNS(SVG_NS, tag);
  for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, String(v));
  if (text !== undefined) node.textContent = text;
  return node;
}

// (Settings can override the system's setting; prefs.js resolves it.)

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

/** ``p`` moved LAND units towards ``q``: in from the end of a cable. */
function inwards(p, q) {
  const len = Math.hypot(q.x - p.x, q.y - p.y) || 1;
  const k = Math.min(LAND, len / 2) / len;
  return { x: p.x + (q.x - p.x) * k, y: p.y + (q.y - p.y) * k };
}

/** The points a packet passes, starting and landing a little in from the hosts. */
function trip(geo, names) {
  const pts = geo.route(names);
  const n = pts.length;
  return [inwards(pts[0], pts[1]), ...pts.slice(1, n - 1), inwards(pts[n - 1], pts[n - 2])];
}

/** Where an outcome mark goes: beside the host, clear of its text and its ARP card. */
function markSpot(geo, name, you = false) {
  const p = geo.pos[name];
  if (geo.plan) {
    // Beside the host's upright cable; for you (left, below) under the captured counter, and at
    // the right edge on the other side, so that it stays on the map.
    if (p.y < geo.height / 2) return { x: p.x + 20, y: p.y + 94, anchor: "start" };
    if (you) return { x: p.x + 55, y: p.y + 17, anchor: "start" };
    return p.x > geo.width - 160 ? { x: p.x + 50, y: p.y - 60, anchor: "end" } : { x: p.x + 16, y: p.y - 62, anchor: "start" };
  }
  if (low(p)) return { x: p.x - NODE_W / 2 - 10, y: p.y - 8, anchor: "end" };
  return { x: p.x, y: p.y + NODE_H / 2 + 26, anchor: "middle" };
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
  if (!layer || !geo || !anim.path || anim.path.length < 2) return;
  const path = trip(geo, anim.path);

  const still = reducedMotion();
  const start = still ? path[path.length - 1] : path[0];
  const at = (node, p) => {
    const half = Number(node.getAttribute("width")) / 2;
    node.setAttribute("x", String(p.x - half));
    node.setAttribute("y", String(p.y - half));
  };
  const square = (size, attrs) => {
    const node = svg("rect", { width: size, height: size, ...attrs });
    at(node, start);
    return node;
  };

  // The forged reply, and traffic that ends up with the attacker, are the attack.
  // So is a flood.
  const attack = anim.kind === "tcp" || anim.count ? anim.count > 1 : ATTACK.has(anim.outcome);
  const single = anim.kind === "tcp" && anim.count === 1; // the steps of a handshake
  const travel = single || anim.kind === "echo" || anim.outcome === "asked" || anim.outcome === "answered" ? QUICK_MS : TRAVEL_MS;
  const g = svg("g", { class: `packet ${attack ? "packet-attack" : "packet-normal"}` });
  const ghosts = [];
  if (!still) {
    for (const { size, opacity } of TRAIL) {
      const ghost = square(size, { class: "packet-ghost", "fill-opacity": opacity });
      ghosts.push(ghost); // ghosts[0] is the nearest one
      g.prepend(ghost);
    }
  }
  const dot = square(SIZE, { class: "packet-dot" });
  // The label rides above the cables on a small plate, kept in the gap between the hosts
  // at the sides so it never covers a host's name.
  const labelBg = svg("rect", { class: "packet-label-bg", height: 26 });
  const label = svg("text", { class: "packet-label", "text-anchor": "middle" }, opts.label || shortMacs(anim.label));
  g.append(dot, labelBg, label);
  layer.appendChild(g);
  const width = label.getComputedTextLength() + 16;
  const [left, right] = geo.plan ? geo.plan.label : geo.span;
  const lo = left + width / 2 + 8;
  const hi = right - width / 2 - 8;
  labelBg.setAttribute("width", String(width));
  const place = (p) => {
    at(dot, p);
    const x = lo <= hi ? Math.min(hi, Math.max(lo, p.x)) : (lo + hi) / 2;
    const y = geo.plan ? geo.plan.label[2] : Math.min(p.y, geo.top) - 24;
    label.setAttribute("x", String(x));
    label.setAttribute("y", String(y));
    labelBg.setAttribute("x", String(x - width / 2));
    labelBg.setAttribute("y", String(y - 19));
  };
  place(start);

  if (still) {
    await wait(STILL_MS * slow);
  } else {
    await tween(travel * slow, (t) => {
      const k = ease(t);
      place(along(path, k));
      // Each ghost trails a little further behind; they all catch up on arrival.
      const spread = 1 - t * t * t; // full length most of the way, closing up at the end
      ghosts.forEach((ghost, i) => at(ghost, along(path, Math.max(0, k - (i + 1) * TRAIL_GAP * spread))));
    });
  }
  g.remove();

  if (!still) arrivalRing(layer, path[path.length - 1], attack, slow);

  const mark = (anim.kind === "tcp" ? TCP_MARK : OUTCOME_MARK)[anim.outcome];
  if (mark) {
    const s = markSpot(geo, anim.to, anim.outcome === "intercepted" || anim.outcome === "kept");
    const m = svg("g", { class: `packet-mark ${mark.cls}` });
    layer.appendChild(m);
    if (mark.glyph) {
      // The drawn mark, then the word, laid out together around the anchor point.
      const text = svg("text", { y: s.y, "text-anchor": "start" }, mark.text);
      m.appendChild(text);
      const total = GLYPH + GLYPH_GAP + text.getComputedTextLength();
      const left = s.anchor === "end" ? s.x - total : s.anchor === "middle" ? s.x - total / 2 : s.x;
      text.setAttribute("x", String(left + GLYPH + GLYPH_GAP));
      const glyph = (x, y, size) => svg("path", {
        d: MARK_PATHS[mark.glyph], transform: `translate(${x} ${y}) scale(${size / 12})`, class: "mark-glyph",
      });
      if (mark.stopped || mark.onCable) {
        // A box on the cable, where the packet stopped: with a red cross for a blocked one.
        const end = path[path.length - 1];
        const box = square(BLOCKED, { class: mark.onCable ? "full-box" : "blocked-box" });
        at(box, end);
        const cross = glyph(end.x - 7, end.y - 7, 14);
        cross.classList.add(mark.onCable ? "full-cells" : "blocked-cross");
        m.insertBefore(box, text);
        m.insertBefore(cross, text);
        text.setAttribute("x", String(s.anchor === "start" ? s.x : s.x - text.getComputedTextLength() / 2));
      } else {
        m.insertBefore(glyph(left, s.y - GLYPH + 2, GLYPH), text);
      }
    } else {
      // Long marks go on two lines: "captured" / "(not forwarded)".
      const text = svg("text", { x: s.x, y: s.y, "text-anchor": s.anchor });
      mark.text.split(/ (?=\()/).forEach((part, i) => {
        text.appendChild(svg("tspan", { x: s.x, dy: i ? 22 : 0 }, part));
      });
      m.appendChild(text);
    }
    await wait(MARK_MS * slow);
    m.remove();
  }
}

/** A square outline that spreads out and fades where a packet lands. Not awaited. */
function arrivalRing(layer, p, attack, slow = 1) {
  const ring = svg("rect", { class: `packet-ring ${attack ? "packet-ring-attack" : "packet-ring-normal"}` });
  layer.appendChild(ring);
  tween(RING_MS * slow, (t) => {
    const size = SIZE + RING_GROWTH * t;
    ring.setAttribute("width", String(size));
    ring.setAttribute("height", String(size));
    ring.setAttribute("x", String(p.x - size / 2));
    ring.setAttribute("y", String(p.y - size / 2));
    ring.setAttribute("stroke-opacity", (1 - t).toFixed(2));
  }).then(() => ring.remove());
}

/**
 * Play animations one after another (a broadcast's packets at the same time); resolves
 * when the last one has finished.
 * @param {AnimateOptions} [opts]
 */
export async function animatePackets(layer, geo, animations, opts = {}) {
  let together = [];
  for (const anim of animations || []) {
    if (anim.together) {
      together.push(animatePacket(layer, geo, anim, opts));
      continue;
    }
    await Promise.all(together);
    together = [];
    await animatePacket(layer, geo, anim, opts);
  }
  await Promise.all(together);
}
