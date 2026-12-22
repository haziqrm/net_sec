// The network map as SVG components: cables, hosts, ARP cards and tags, plus an
// empty packets layer that the imperative animation draws into.
//
// MACs on the map are always short ("..:09"). Full MACs appear only in the terminal
// and, once discovered, in the host details tooltip.
import { forwardRef, useImperativeHandle, useMemo, useRef } from "react";
import { MARK_PATHS } from "../components/Mark.jsx";
import { IconRects, iconBox } from "../components/PixelIcons.jsx";
import { knows, linkStates, shortMacs } from "../format.js";
import { animatePackets } from "./packets.js";
import {
  BADGE_HEAD, BADGE_W, BUS_Y, CH, ICON, NODE_H, NODE_W, ROW_H, VIEW_H, VIEW_W, geometry,
} from "./geometry.js";

function Icons() {
  const sym = (id, name) => (
    <symbol id={id} viewBox={iconBox(name)} shapeRendering="crispEdges" key={id}><IconRects name={name} /></symbol>
  );
  const mark = (id, name) => (
    <symbol id={id} viewBox="0 0 12 12" shapeRendering="crispEdges" key={id}><path d={MARK_PATHS[name]} /></symbol>
  );
  return (
    <defs>
      {sym(ICON.victim, "victim")}
      {sym(ICON.gateway, "gateway")}
      {sym(ICON.attacker, "attacker")}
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
        data-flow={attack || state === "normal" ? "busy" : "quiet"} />
    </>
  );
}

// A cable's state as a plain label: text cut out of the cable by a halo in the map's own
// background colour, not a filled box.
function Tag({ x, y, text, cls }) {
  return (
    <g className={`tag ${cls}`}>
      <text x={x} y={y + 6} textAnchor="middle" className="tag-text">{text}</text>
    </g>
  );
}

function Cables({ snap, geo }) {
  const { toGateway, toAttacker, victimSide } = linkStates(snap);
  const { port, junction } = geo;
  const toJunction = port.victim ? junction.x - port.victim.x : 0;
  return (
    <g id="layer-links">
      {port.victim && <Cable id="link-victim-junction" a={port.victim} b={junction} state={victimSide} />}
      {port.gateway && <Cable id="link-junction-gateway" a={junction} b={port.gateway} state={toGateway} from={toJunction} />}
      {port.attacker && <Cable id="link-junction-attacker" a={junction} b={port.attacker} state={toAttacker} from={toJunction} />}
    </g>
  );
}

// Tags cross the attacker's drop cable, in the gap between the victim's and the
// gateway's names.
function Tags({ snap, geo }) {
  const { toGateway, toAttacker } = linkStates(snap);
  const { port, junction } = geo;
  const midDrop = (junction.y + (port.attacker ? port.attacker.y : junction.y)) / 2 - 8;
  const drop = toAttacker === "intercepted" ? ["intercepted (not forwarded)", "tag-intercepted"]
    : toAttacker === "poisoned" ? ["poisoned", "tag-poisoned"] : null;
  return (
    <g id="layer-tags">
      {drop && <Tag x={junction.x} y={midDrop} text={drop[0]} cls={drop[1]} />}
      {toGateway === "bypassed" && port.gateway && (
        <Tag x={(junction.x + port.gateway.x) / 2} y={BUS_Y - 20} text="bypassed" cls="tag-bypassed" />
      )}
    </g>
  );
}

function HostNode({ host, p, reveal, described, lit }) {
  const isYou = host.name === "attacker";
  const known = knows(reveal, host.name);
  const x = p.x - NODE_W / 2;
  const y = p.y - NODE_H / 2;
  const [iw, ih] = isYou ? [90, 67.5] : [75, 56.25];
  // Focusable so the details tooltip works from the keyboard. The name holds no addresses.
  return (
    <g
      id={`node-${host.name}`}
      className={`node node-${host.name}` + (lit ? " lit" : "")}
      tabIndex={0}
      data-host={host.name}
      aria-label={isYou ? "your host (you)" : `${host.role} host`}
      aria-describedby={described ? "map-tip" : undefined}
    >
      <rect x={x} y={y} width={NODE_W} height={NODE_H} className="node-plate" />
      <Use id={ICON[host.name] || ICON.victim} x={p.x - iw / 2} y={p.y + 3 - ih} w={iw} h={ih} className="node-icon" />
      <text x={p.x} y={p.y + 35} textAnchor="middle" className="node-role">{isYou ? "YOU" : host.role}</text>
      <text x={p.x} y={p.y + 57} textAnchor="middle" className="node-addr">
        {known ? host.ip : "IP ?"}|{known ? shortMacs(host.mac) : "MAC ?"}
      </text>
      {/* The worked example's highlight: a drawn outline, not only a colour. */}
      {lit && <rect x={x - 6} y={y - 1} width={NODE_W + 12} height={NODE_H + 5} className="spot-ring" />}
    </g>
  );
}

// ARP card (teaching view). Before arp-scan it says "scan to discover" and holds no rows.
function ArpCard({ host, p, reveal, ownerOfIp, lit }) {
  const hidden = !knows(reveal, host.name);
  const rows = hidden || !host.arp.length ? [null] : host.arp;
  const h = BADGE_HEAD + rows.length * ROW_H + 4;
  let x;
  let y;
  if (p.badge === "above-left" || p.badge === "above-right") { x = p.x - BADGE_W / 2; y = p.y - NODE_H / 2 - 6 - h; }
  else { x = p.x + NODE_W / 2 + 20; y = p.y - NODE_H / 2 - 6; }

  const changed = !hidden && host.arp.some((r) => r.changed);
  return (
    <g id={`badge-${host.name}`} className={"badge" + (changed ? " badge-changed" : "") + (lit ? " lit" : "")}>
      {lit && <rect x={x - 3} y={y - 5} width={BADGE_W + 6} height={h + 6} className="spot-ring" />}
      <rect x={x} y={y} width={BADGE_W} height={h} className="badge-box" />
      <text x={x + 6} y={y + 17} className="badge-title">
        {host.name === "attacker" ? "your ARP table" : `${host.name}'s ARP table`}
      </text>
      {/* Changed by the last command: a green word, not a filled chip. */}
      {changed && (
        <text x={x + BADGE_W - 6} y={y + 17} textAnchor="end" className="chip-text">updated</text>
      )}
      {rows.map((row, i) => {
        const ry = y + BADGE_HEAD + i * ROW_H;
        if (row === null) {
          return (
            <text key="empty" x={x + 6} y={ry + 15} className="badge-empty">
              {hidden ? "scan to discover" : "(empty)"}
            </text>
          );
        }
        const owner = row.owner || "nobody";
        const wrong = ownerOfIp[row.ip] !== undefined && ownerOfIp[row.ip] !== row.owner;
        return (
          <g key={row.ip}>
            {row.changed && (
              <rect x={x} y={ry - 1} width={BADGE_W} height={ROW_H + 1} className="row-changed" />
            )}
            <text x={x + 6} y={ry + 15} className="badge-row">
              <tspan>{`${row.ip} → ${shortMacs(row.mac)} `}</tspan>
              <tspan className={wrong ? "owner-bad" : "owner"}>{wrong ? `${owner}!` : owner}</tspan>
            </text>
            {row.locked && <Use id="icon-lock" x={x + BADGE_W - 22} y={ry} w={18} className="lock-icon" />}
          </g>
        );
      })}
    </g>
  );
}

// How many packets you have captured, beside your own host.
function CapturedCounter({ p, count, lit }) {
  const text = `captured: ${count}`;
  const x = p.x + NODE_W / 2 + 20;
  const y = p.y - 60;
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
 * @param {{snap: import("../types").Snapshot|null, reveal: import("../types").Reveal, tipHost: ?string}} props
 * ``reveal`` null shows every address (replays). ``spot`` lists what to outline in the
 * worked example: host names, "arp:victim" or "counter"; the rest of the map is dimmed.
 */
const NetworkMap = forwardRef(function NetworkMap({ snap, reveal, tipHost, spot }, ref) {
  const packets = useRef(null);
  const geo = useMemo(() => (snap ? geometry(snap.hosts) : null), [snap]);
  const geoRef = useRef(geo);
  geoRef.current = geo;

  useImperativeHandle(ref, () => ({
    // Packets travel on the map as it is drawn now (the old state).
    animate: (animations, opts) => animatePackets(packets.current, geoRef.current, animations, opts),
  }), []);

  const ownerOfIp = {};
  if (snap) for (const h of snap.hosts) ownerOfIp[h.ip] = h.name;

  return (
    <svg
      id="map"
      viewBox={`0 0 ${VIEW_W} ${VIEW_H}`}
      role="group"
      aria-label="Network map. Hover, focus or tap a host for details."
      className={[snap && snap.defence ? "defence-on" : "", spot && spot.length ? "spotlit" : ""].join(" ").trim() || undefined}
    >
      <Icons />
      {snap && <Cables snap={snap} geo={geo} />}
      <g id="layer-nodes">
        {snap && snap.hosts.map((h) => (
          <HostNode key={h.name} host={h} p={geo.pos[h.name]} reveal={reveal} described={tipHost === h.name}
            lit={!!spot && spot.includes(h.name)} />
        ))}
      </g>
      {/* Only the victim's ARP card stays on the map; the gateway's and your own table
          are in the host details tooltip. */}
      <g id="layer-badges">
        {snap && snap.hosts.filter((h) => h.name === "victim").map((h) => (
          <ArpCard key={h.name} host={h} p={geo.pos[h.name]} reveal={reveal} ownerOfIp={ownerOfIp}
            lit={!!spot && spot.includes(`arp:${h.name}`)} />
        ))}
        {snap && geo.pos.attacker && <CapturedCounter p={geo.pos.attacker} count={snap.captured_count}
          lit={!!spot && spot.includes("counter")} />}
      </g>
      {snap && <Tags snap={snap} geo={geo} />}
      <g id="layer-packets" ref={packets} />
    </svg>
  );
});

export default NetworkMap;
