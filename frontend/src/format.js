// Small text helpers shared by the components.
// @ts-check

/** "arp-1" -> "ARP › Level 1". @param {import("./types").Level} level */
export function levelCrumb(level) {
  const m = /^([a-z]+)-(\d+)$/i.exec(level.id);
  return m ? `${m[1].toUpperCase()} › Level ${m[2]}` : level.title;
}

/** "ARP Level 1: Man in the middle" -> "Man in the middle". @param {import("./types").Level} level */
export function levelSubtitle(level) {
  const i = level.title.indexOf(":");
  return i >= 0 ? level.title.slice(i + 1).trim() : "";
}

/** Class for a terminal output line. @param {string} line */
export function outputClass(line) {
  if (line.startsWith("[sim]")) return "term-sim";
  if (line.startsWith("[teaching view]")) return "term-teach";
  return "";
}

/** Time since ``start`` (ms epoch), as T+mm:ss. @param {number} start */
export function stamp(start) {
  const s = Math.floor((Date.now() - start) / 1000);
  const mm = String(Math.floor(s / 60)).padStart(2, "0");
  const ss = String(s % 60).padStart(2, "0");
  return `T+${mm}:${ss}`;
}

/**
 * One line under the map describing the state of the network.
 * @param {import("./types").Snapshot} snap
 */
export function statusOf(snap) {
  return { text: `Status: ${snap.status.text}`, cls: `state-${snap.status.state}` };
}

// "aa:aa:aa:aa:aa:09" -> "..:09", also inside longer text. The map only ever shows short MACs.
const MAC_RE = /\b(?:[0-9a-f]{2}:){5}([0-9a-f]{2})\b/gi;
/** @param {string} text */
/**
 * Whether the map may show ``name``'s addresses. ``reveal`` null shows everything
 * (the defended replay). ``scan`` is true once arp-scan has run, or a list of the
 * hosts revealed so far while the worked example reveals them one at a time.
 * @param {import("./types").Reveal} reveal
 * @param {string} name
 */
export function knows(reveal, name) {
  if (!reveal) return true;
  if (name === "attacker") return !!reveal.self;
  return Array.isArray(reveal.scan) ? reveal.scan.includes(name) : !!reveal.scan;
}

export function shortMacs(text) {
  return String(text).replace(MAC_RE, "..:$1");
}

/**
 * The state of each cable segment on the map.
 * @param {import("./types").Snapshot} snap
 */
export function linkStates(snap) {
  /** @type {Record<string, string>} */
  const state = {};
  for (const l of snap.links) state[l.id] = l.state;
  const toGateway = state["junction-gateway"] || "normal";
  const toAttacker = state["junction-attacker"] || "idle";
  const victimSide = state["victim-junction"] || "normal";
  return { toGateway, toAttacker, victimSide };
}

const LEGEND_ORDER = ["normal", "poisoned", "intercepted", "bypassed"];

/**
 * Cable states currently drawn, in legend order (unused cables are not listed).
 * @param {import("./types").Snapshot} snap
 */
export function presentStates(snap) {
  const s = linkStates(snap);
  const on = new Set([s.toGateway, s.toAttacker, s.victimSide]);
  return LEGEND_ORDER.filter((name) => on.has(name));
}
