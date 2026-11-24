// Packet animation. Imperative on purpose: dots are added to the packets layer,
// moved with requestAnimationFrame, and removed, without any React state updates per
// frame. React never renders children into that layer, so it leaves these alone.
// @ts-check
import { shortMacs } from "../format.js";
import { NODE_H, NODE_W, VIEW_W } from "./geometry.js";

const SVG_NS = "http://www.w3.org/2000/svg";
const TRAVEL_MS = 1000;
const MARK_MS = 700;
const OUTCOME_MARK = {
  accepted: { text: "✓ accepted", cls: "mark-ok" },
  delivered: { text: "✓ delivered", cls: "mark-ok" },
  rejected: { text: "✗ rejected", cls: "mark-bad" },
  ignored: { text: "✗ ignored", cls: "mark-bad" },
  intercepted: { text: "captured (not forwarded)", cls: "mark-captured" },
};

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

/** Where an outcome mark goes: beside the host, clear of its plate and its ARP card. */
function markSpot(geo, name) {
  const p = geo.pos[name];
  if (name === "attacker") return { x: p.x - NODE_W / 2 - 14, y: p.y + 8, anchor: "end" };
  return { x: p.x, y: p.y + NODE_H / 2 + 30, anchor: "middle" };
}

/**
 * Move one packet along the cables, then show its outcome.
 * @param {SVGGElement} layer
 * @param {import("./geometry.js").Geometry} geo
 * @param {import("../types").Animation} anim
 */
async function animatePacket(layer, geo, anim) {
  if (!layer || !geo || !geo.port[anim.from] || !geo.port[anim.to]) return;
  const path = [geo.port[anim.from], geo.junction, geo.port[anim.to]];

  const g = svg("g", { class: `packet packet-${anim.kind}` });
  const dot = svg("circle", { r: 11, cx: path[0].x, cy: path[0].y, class: "packet-dot" });
  const label = svg("text", { x: path[0].x, y: path[0].y - 22, class: "packet-label", "text-anchor": "middle" },
    shortMacs(anim.label));
  g.append(dot, label);
  layer.appendChild(g);

  if (!reducedMotion()) {
    await tween(TRAVEL_MS, (t) => {
      const p = along(path, ease(t));
      dot.setAttribute("cx", String(p.x));
      dot.setAttribute("cy", String(p.y));
      label.setAttribute("x", String(Math.min(VIEW_W - 140, Math.max(140, p.x))));
      label.setAttribute("y", String(p.y - 22));
    });
  }
  g.remove();

  const mark = OUTCOME_MARK[anim.outcome];
  if (mark) {
    const s = markSpot(geo, anim.to);
    // Long marks go on two lines: "captured" / "(not forwarded)".
    const m = svg("text", { x: s.x, y: s.y, class: `packet-mark ${mark.cls}`, "text-anchor": s.anchor });
    mark.text.split(/ (?=\()/).forEach((part, i) => {
      m.appendChild(svg("tspan", { x: s.x, dy: i ? 26 : 0 }, part));
    });
    layer.appendChild(m);
    await wait(MARK_MS);
    m.remove();
  }
}

/** Play animations one after another; resolves when the last one has finished. */
export async function animatePackets(layer, geo, animations) {
  for (const anim of animations || []) await animatePacket(layer, geo, anim);
}
