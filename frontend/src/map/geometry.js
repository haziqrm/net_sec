// Map geometry, worked out from the level's topology: where each host is, where each cable
// starts and ends, and where a host's ARP card goes. Every size is in SVG units, which are
// about the design's pixels when the window is 1440x1024.
//
// A cable leaves a host sideways at the height of its icon, or from the top or bottom when
// the other end is above or below. At a junction (a point with no drawing) it ends exactly.
//
// A level with more hosts brings a plan: the map's size, where the ARP cards go and the strip
// for packet labels. Its cables run up and down between the hosts and a shared cable, and its
// ARP cards have one line for each entry.
// @ts-check

export const VIEW_W = 820;
export const VIEW_H = 354;
export const NODE_W = 184; // a host's area: its icon, name and addresses
export const NODE_H = 128;
export const BADGE_W = 308; // room for the title and the word "updated"
export const ROW_H = 40; // an entry: address, MAC and type, and below them whose MAC it is
export const BADGE_HEAD = 22;
export const CH = 11.4; // width of one character of 19-unit monospace text
export const PLAN_BADGE_W = 290; // the same card on a planned map, with one line for each entry
export const PLAN_ROW_H = 21;
const PLAN_GAP = 68; // from the middle of a host to where its upright cable ends
const LINK_GAP = 90; // from the middle of a host to where its cable ends
const ICON_UP = 25; // a host's icon is this far above its middle

/**
 * @typedef {{x: number, y: number}} Point
 * @typedef {{id: string, a: Point, b: Point, from: number}} Cable
 *   ``from`` is how far along its route the cable starts (for the signal running on it)
 * @typedef {{pos: Record<string, Point>, cables: Cable[],
 *            route: (path: string[]) => Point[], top: number, span: [number, number],
 *            plan: ?import("../types").MapPlan, width: number, height: number}} Geometry
 *   ``route`` gives the points a packet passes; ``top`` is the height of the highest
 *   cable and ``span`` the space between the hosts at the sides, for packet labels
 */

/** Whether a host is in the lower half of the map: its card and marks then go beside it. */
export const low = (/** @type {Point} */ p) => p.y > VIEW_H / 2;

/** Where the cable from host ``p`` towards ``q`` starts. @param {Point} p @param {Point} q @param {number} [gap] of an upright cable @returns {Point} */
function port(p, q, gap = LINK_GAP) {
  const dx = q.x - p.x;
  const dy = q.y - p.y;
  if (Math.abs(dx) >= Math.abs(dy)) return { x: p.x + Math.sign(dx) * LINK_GAP, y: p.y - ICON_UP };
  return { x: p.x, y: p.y + Math.sign(dy) * gap };
}

/** @param {import("../types").Topology} topology @returns {Geometry} */
export function geometry(topology) {
  const plan = topology.plan || null;
  /** @type {Record<string, Point>} */
  const pos = {};
  for (const h of topology.hosts) pos[h.id] = { x: h.x, y: h.y };
  /** @type {Record<string, Point>} */
  const at = { ...pos };
  for (const j of topology.junctions) at[j.id] = { x: j.x, y: j.y };

  /** The end of a cable at ``name``, coming from ``other``. @param {string} name @param {string} other */
  const end = (name, other) => (pos[name] ? port(pos[name], at[other], plan ? PLAN_GAP : LINK_GAP) : at[name]);

  /** @type {Record<string, number>} how far along its route each point is */
  const reached = {};
  const cables = topology.links.map((l) => {
    const a = end(l.a, l.b);
    const b = end(l.b, l.a);
    const from = reached[l.a] || 0;
    reached[l.b] = from + Math.hypot(b.x - a.x, b.y - a.y);
    return { id: l.id, a, b, from };
  });

  const ends = cables.flatMap((c) => [c.a, c.b]);
  const sides = topology.links.flatMap((l) => [[l.a, l.b], [l.b, l.a]])
    .filter(([n, o]) => pos[n] && end(n, o).x !== pos[n].x).map(([n, o]) => end(n, o).x);
  return {
    pos,
    cables,
    plan,
    width: plan ? plan.width : VIEW_W,
    height: plan ? plan.height : VIEW_H,
    route: (path) => path.map((name, i) => {
      if (i === 0) return end(name, path[1]);
      if (i === path.length - 1) return end(name, path[i - 1]);
      // Through a host: on a planned map at the height of its icon, clear of its table.
      return plan && pos[name] ? { x: pos[name].x, y: pos[name].y - ICON_UP } : at[name];
    }),
    top: Math.min(...ends.map((p) => p.y)),
    span: sides.length ? [Math.min(...sides), Math.max(...sides)] : [0, VIEW_W],
  };
}
