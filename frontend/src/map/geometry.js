// Map layout. The hosts share one cable (a bus): the victim and the gateway sit on it,
// and the attacker's drop cable joins it at a junction between them. Every size is in
// SVG units; the viewBox is small enough that the smallest text (21 units) is at least
// 13px on screen at 1280x720, even with the briefing drawer open.
// @ts-check

export const VIEW_W = 820;
export const VIEW_H = 390;
export const NODE_W = 196;
export const NODE_H = 92;
export const BADGE_W = 374; // room for the title and the word "updated"
export const ROW_H = 30;
export const BADGE_HEAD = 32;
export const CH = 12.6; // width of one character of 21-unit monospace text
export const BUS_Y = 166;

/** Plate centres for the level's hosts. Victim left, gateway right, attacker below. */
const PLACES = {
  victim: { x: 118, y: 166, badge: "above-left" },
  gateway: { x: 702, y: 166, badge: "above-right" },
  attacker: { x: 318, y: 300, badge: "right" },
};

export const ICON = { victim: "icon-laptop", gateway: "icon-router", attacker: "icon-hood" };

/**
 * @typedef {{x: number, y: number}} Point
 * @typedef {{pos: Record<string, Point & {badge: string}>, junction: Point, port: Record<string, Point>}} Geometry
 */

/**
 * Plate centres, the junction, and where each host's cable meets its plate.
 * @param {import("../types").Host[]} hosts
 * @returns {Geometry}
 */
export function geometry(hosts) {
  /** @type {Geometry["pos"]} */
  const pos = {};
  for (const h of hosts) {
    const p = PLACES[h.name] || { x: h.x, y: h.y, badge: "right" };
    pos[h.name] = { ...p };
  }
  const att = pos.attacker || { x: VIEW_W / 2, y: VIEW_H - 60 };
  const junction = { x: att.x, y: BUS_Y };
  /** @type {Record<string, Point>} */
  const port = {};
  for (const [name, p] of Object.entries(pos)) {
    if (name === "attacker") port[name] = { x: p.x, y: p.y - NODE_H / 2 };
    else if (p.x < junction.x) port[name] = { x: p.x + NODE_W / 2, y: BUS_Y };
    else port[name] = { x: p.x - NODE_W / 2, y: BUS_Y };
  }
  return { pos, junction, port };
}
