// The network map as SVG components: cables, hosts, ARP cards and tags, plus an
// empty packets layer that the imperative animation draws into.
//
// MACs on the map are always short ("..:09"). Full MACs appear only in the terminal
// and, once discovered, in the host details tooltip.
import { forwardRef, useImperativeHandle, useMemo, useRef } from "react";
import { MARK_PATHS } from "../components/Mark.jsx";
import { IconRects, iconBox } from "../components/PixelIcons.jsx";
import { shortMacs, whose } from "../format.js";
import { animatePackets } from "./packets.js";
import {
  BADGE_HEAD, BADGE_W, CH, NODE_H, NODE_W, PLAN_BADGE_W, PLAN_ROW_H, ROW_H, VIEW_H, VIEW_W, geometry, low,
} from "./geometry.js";

/** The drawings a host can have, by the topology's icon name. */
const HOST_ICONS = ["laptop", "router", "server", "hood", "hosts"];
export const hostIcon = (icon) => `icon-${HOST_ICONS.includes(icon) ? icon : "laptop"}`;

function Icons() {
  const sym = (id, name) => (
    <symbol id={id} viewBox={iconBox(name)} shapeRendering="crispEdges" key={id}><IconRects name={name} /></symbol>
  );
  const mark = (id, name) => (
    <symbol id={id} viewBox="0 0 12 12" shapeRendering="crispEdges" key={id}><path d={MARK_PATHS[name]} /></symbol>
  );
  return (
    <defs>
      {HOST_ICONS.map((name) => sym(`icon-${name}`, name))}
      {mark("icon-lock", "lock")}
      {mark("icon-eye", "eye")}
    </defs>
  );
}

const Use = ({ id, x, y, w, h = w, className }) => (
  <use href={`#${id}`} x={x} y={y} width={w} height={h} className={className} />
);

// A cable and the signal running along it from a to b (crt.js moves it). ``from`` is how
// far along its route the cable starts, so the signal runs on from one to the next.
function Cable({ id, a, b, state, from = 0 }) {
  const d = `M${a.x},${a.y} L${b.x},${b.y}`;
  const attack = state === "poisoned" || state === "intercepted";
  return (
    <>
      <path id={id} d={d} className={`cable cable-${state}`} />
      <path d={d} className={"signal" + (attack ? " signal-attack" : "")} data-from={from}
        data-flow={attack || state === "normal" || state === "connected" ? "busy" : "quiet"} />
    </>
  );
}

// A cable's state as a plain label: text cut out of the cable by a halo in the map's own
// background colour, not a filled box.
function Tag({ x, y, text, cls, anchor = "middle" }) {
  return (
    <g className={`tag ${cls}`}>
      <text x={x} y={y + 6} textAnchor={anchor} className="tag-text">{text}</text>
    </g>
  );
}

function Cables({ snap, geo }) {
  const state = Object.fromEntries(snap.links.map((l) => [l.id, l.state]));
  return (
    <g id="layer-links">
      {geo.cables.map((c) => <Cable key={c.id} id={`link-${c.id}`} a={c.a} b={c.b} from={c.from} state={state[c.id] || "idle"} />)}
    </g>
  );
}

const TAG_SLACK = 16; // how far a label may reach past the ends of the side cables

// The labels the server gives the cables: above a level cable, across an upright one.
function Tags({ snap, geo }) {
  const byId = Object.fromEntries(geo.cables.map((c) => [c.id, c]));
  return (
    <g id="layer-tags">
      {snap.links.filter((l) => l.label && byId[l.id]).map((l) => {
        const { a, b } = byId[l.id];
        const upright = Math.abs(b.y - a.y) > Math.abs(b.x - a.x);
        // A planned map has room beside its short upright cables.
        if (geo.plan && upright) {
          return <Tag key={l.id} x={a.x + 16} y={(a.y + b.y) / 2} text={l.label} cls={`tag-${l.state}`} anchor="start" />;
        }
        // Across an upright cable the label is level with the hosts' names: keep it between them.
        const half = (l.label.length * CH) / 2 - TAG_SLACK;
        const mid = (a.x + b.x) / 2;
        const x = upright ? Math.max(geo.span[0] + half, Math.min(geo.span[1] - half, mid)) : mid;
        return <Tag key={l.id} x={x} y={(a.y + b.y) / 2 - (upright ? 8 : 20)} text={l.label} cls={`tag-${l.state}`} />;
      })}
    </g>
  );
}

function HostNode({ host, isYou, p, known, described, lit }) {
  const x = p.x - NODE_W / 2;
  const y = p.y - NODE_H / 2;
  const [iw, ih] = isYou ? [90, 67.5] : [75, 56.25];
  // Focusable so the details tooltip works from the keyboard. The name holds no addresses.
  return (
    <g
      id={`node-${host.name}`}
      className={`node node-${host.name}` + (isYou ? " node-you" : "") + (lit ? " lit" : "")}
      tabIndex={0}
      data-host={host.name}
      aria-label={isYou ? "your host (you)" : `${host.role} host`}
      aria-describedby={described ? "map-tip" : undefined}
    >
      <rect x={x} y={y} width={NODE_W} height={NODE_H} className="node-plate" />
      <Use id={hostIcon(host.icon)} x={p.x - iw / 2} y={p.y + 3 - ih} w={iw} h={ih} className="node-icon" />
      <text x={p.x} y={p.y + 35} textAnchor="middle" className="node-role">{isYou ? "YOU" : host.role}</text>
      <text x={p.x} y={p.y + 57} textAnchor="middle" className="node-addr">
        {!known ? "IP ?|MAC ?" : host.mac ? `${host.ip}|${shortMacs(host.mac)}` : host.ip}
      </text>
      {host.group && <text x={p.x} y={p.y + 79} textAnchor="middle" className="node-addr">{host.group.count} hosts</text>}
      {/* The worked example's highlight: a drawn outline, not only a colour. */}
      {lit && <rect x={x - 6} y={y - 1} width={NODE_W + 12} height={NODE_H + 5} className="spot-ring" />}
    </g>
  );
}

// ARP card (teaching view). Until the host is discovered it holds no rows.
// ``at`` is where a planned map puts it; there an entry is one line, without whose MAC it is
// (a wrong one is still green), and the title is short.
function ArpCard({ host, isYou, p, lit, at }) {
  const BADGE = at ? PLAN_BADGE_W : BADGE_W;
  const ROW = at ? PLAN_ROW_H : ROW_H;
  const hidden = !host.known;
  const rows = hidden || !host.arp.length ? [null] : host.arp;
  const h = BADGE_HEAD + (rows[0] ? rows.length * ROW : ROW_H / 2) + 4;
  let x;
  let y;
  if (at) [x, y] = at;
  else if (!low(p)) { x = Math.max(0, Math.min(p.x - BADGE_W / 2, VIEW_W - BADGE_W)); y = p.y - NODE_H / 2 - 6 - h; }
  else { x = p.x + NODE_W / 2 + 20; y = p.y - NODE_H / 2 - 6; }

  const changed = !hidden && host.arp.some((r) => r.changed);
  return (
    <g id={`badge-${host.name}`} className={"badge" + (changed ? " badge-changed" : "") + (lit ? " lit" : "")}>
      {lit && <rect x={x - 3} y={y - 5} width={BADGE + 6} height={h + 6} className="spot-ring" />}
      <rect x={x} y={y} width={BADGE} height={h} className="badge-box" />
      <text x={x + 6} y={y + 17} className="badge-title">
        {isYou ? "your ARP table" : `${whose(host.name)} ${at ? "table" : "ARP table"}`}
      </text>
      {/* Changed by the last command: a green word, not a filled chip. */}
      {changed && (
        <text x={x + BADGE - 6} y={y + 17} textAnchor="end" className="chip-text">updated</text>
      )}
      {rows.map((row, i) => {
        const ry = y + BADGE_HEAD + i * ROW;
        if (row === null) {
          return (
            <text key="empty" x={x + 6} y={ry + 15} className="badge-empty">
              {hidden ? "not discovered yet" : "(empty)"}
            </text>
          );
        }
        const owner = row.owner ? `${whose(row.owner)} MAC` : "nobody's MAC";
        const { wrong } = row;
        return (
          <g key={i}>
            {row.changed && (
              <rect x={x} y={ry - 1} width={BADGE} height={ROW + 1} className="row-changed" />
            )}
            <text x={x + 6} y={ry + 15} className={at && wrong ? "badge-row owner-bad" : "badge-row"}>
              {row.ip === "?" ? "IP ? MAC ?" : `${row.ip} ${shortMacs(row.mac)}`}
            </text>
            {!at && <text x={x + 6} y={ry + 34} className={wrong ? "badge-row owner-bad" : "badge-row owner"}>{owner}</text>}
            {/* The entry's type, with a lock for a static one. */}
            <text x={x + BADGE - 6} y={ry + 15} textAnchor="end" className={row.locked ? "badge-static" : "badge-row"}>
              {row.locked ? "static" : "dynamic"}
            </text>
            {row.locked && <Use id="icon-lock" x={x + BADGE - 6 - 6 * CH - 22} y={ry} w={18} className="lock-icon" />}
          </g>
        );
      })}
    </g>
  );
}

// How many packets you have captured, beside your own host.
function CapturedCounter({ p, count, lit, plan }) {
  const text = `captured: ${count}`;
  const x = p.x + (plan ? 55 : NODE_W / 2 + 20);
  const y = p.y - (plan ? 33 : 60);
  const w = 32 + text.length * CH + 8;
  return (
    <g id="captured-counter" className={"counter" + (count > 0 ? " counter-hit" : "") + (lit ? " lit" : "")}>
      {lit && <rect x={x - 8} y={y - 8} width={w + 16} height={44} className="spot-ring" />}
      <rect x={x} y={y} width={w} height={28} className="badge-box" />
      <Use id="icon-eye" x={x + 4} y={y + 4} w={20} className="eye-icon" />
      <text x={x + 32} y={y + 20} className="badge-extra">{text}</text>
    </g>
  );
}

/**
 * @param {{snap: import("../types").Snapshot|null, tipHost: ?string, spot: ?string[]}} props
 * ``spot`` lists what to outline in the
 * worked example: host names, "arp:victim" or "counter"; the rest of the map is dimmed.
 */
const NetworkMap = forwardRef(function NetworkMap({ snap, tipHost, spot }, ref) {
  const packets = useRef(null);
  const geo = useMemo(() => (snap ? geometry(snap.topology) : null), [snap]);
  const geoRef = useRef(geo);
  geoRef.current = geo;

  useImperativeHandle(ref, () => ({
    // Packets travel on the map as it is drawn now (the old state).
    animate: (animations, opts) => animatePackets(packets.current, geoRef.current, animations, opts),
  }), []);

  const stateOf = Object.fromEntries((snap ? snap.hosts : []).map((h) => [h.name, h]));
  const you = snap && geo.pos[snap.player];

  return (
    <svg
      id="map"
      viewBox={geo ? `0 0 ${geo.width} ${geo.height}` : `0 0 ${VIEW_W} ${VIEW_H}`}
      role="group"
      aria-label="Network map. Hover, focus or tap a host for details."
      className={spot && spot.length ? "spotlit" : undefined}
    >
      <Icons />
      {snap && <Cables snap={snap} geo={geo} />}
      <g id="layer-nodes">
        {snap && snap.topology.hosts.map((h) => (
          <HostNode key={h.id} host={h} isYou={h.id === snap.player} p={geo.pos[h.name]} known={stateOf[h.name].known} described={tipHost === h.name}
            lit={!!spot && spot.includes(h.name)} />
        ))}
      </g>
      {/* The tables the level shows; the others are in the host details tooltip. */}
      <g id="layer-badges">
        {snap && snap.topology.hosts.filter((h) => h.show_table).map((h) => (
          <ArpCard key={h.id} host={stateOf[h.name]} isYou={h.id === snap.player} p={geo.pos[h.id]}
            at={geo.plan ? geo.plan.cards[h.id] : undefined} lit={!!spot && spot.includes(`arp:${h.name}`)} />
        ))}
        {you && snap.captured_count !== undefined && <CapturedCounter p={you} plan={geo.plan} count={snap.captured_count} lit={!!spot && spot.includes("counter")} />}
      </g>
      {snap && <Tags snap={snap} geo={geo} />}
      <g id="layer-packets" ref={packets} />
    </svg>
  );
});

export default NetworkMap;
