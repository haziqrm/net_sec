// Map layout. The hosts share one cable (a bus): the victim and the gateway sit at its
// ends, and the attacker's drop cable joins it at a junction between them. Every size is
// in SVG units, which are the design's pixels: the map is drawn one to one when the
// window is 1440x1024. Its smallest text (19 units) is 13px on screen at 1280x720.
// @ts-check

export const VIEW_W = 771;
export const VIEW_H = 375;
export const NODE_W = 184; // a host's area: its icon, name and addresses
export const NODE_H = 128;
export const BADGE_W = 308; // room for the title and the word "updated"
export const ROW_H = 20;
export const BADGE_HEAD = 22;
export const CH = 11.4; // width of one character of 19-unit monospace text
export const BUS_Y = 105;
const LINK_GAP = 90; // from the middle of a host to where its cable ends

/** Centres of the level's hosts. Victim left, gateway right, attacker below. */
const PLACES = {
  victim: { x: 158, y: 130, badge: "above-left" },
  gateway: { x: 619, y: 130, badge: "above-right" },
  attacker: { x: 386, y: 297, badge: "right" },
};

export const ICON = { victim: "icon-laptop", gateway: "icon-router", attacker: "icon-hood" };

/**
 * @typedef {{x: number, y: number}} Point
 * @typedef {{pos: Record<string, Point & {badge: string}>, junction: Point, port: Record<string, Point>}} Geometry
 */

/**
 * Host centres, the junction, and where each host's cable ends beside it.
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
    if (name === "attacker") port[name] = { x: p.x, y: p.y - LINK_GAP };
    else if (p.x < junction.x) port[name] = { x: p.x + LINK_GAP, y: BUS_Y };
    else port[name] = { x: p.x - LINK_GAP, y: BUS_Y };
  }
  return { pos, junction, port };
}
