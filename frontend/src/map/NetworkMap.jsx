// The network map as SVG components: cables, hosts, ARP cards and tags, plus an
// empty packets layer that the imperative animation draws into.
//
// MACs on the map are always short ("..:09"). Full MACs appear only in the terminal
// and, once discovered, in the host details tooltip.
import { forwardRef, useImperativeHandle, useMemo, useRef } from "react";
import { knows, linkStates, shortMacs } from "../format.js";
import { animatePackets } from "./packets.js";
import {
  BADGE_HEAD, BADGE_W, BUS_Y, CH, ICON, NODE_H, NODE_W, ROW_H, VIEW_H, VIEW_W, geometry,
} from "./geometry.js";

function Icons() {
  const sym = (id, paths) => (
    <symbol id={id} viewBox="0 0 24 24" key={id}>
      {paths.map((d) => <path key={d} d={d} />)}
    </symbol>
  );
  return (
    <defs>
      {sym("icon-laptop", ["M4 5h16v10H4z", "M2 18h20l-2 2H4z", "M7 8h6"])}
      {sym("icon-router", [
        "M3 13h18v6H3z", "M7 16h.01M11 16h.01", "M8 13l-2-6M16 13l2-6", "M9 5a5 5 0 0 1 6 0M7 3a8 8 0 0 1 10 0",
      ])}
      {sym("icon-hood", [
        "M12 2C7 2 4 6 4 11v9h16v-9c0-5-3-9-8-9z", "M8 12c0-2.5 1.8-4.5 4-4.5s4 2 4 4.5v3H8z", "M10 12.5h.01M14 12.5h.01",
      ])}
      {sym("icon-lock", ["M6 11h12v9H6z", "M8.5 11V8a3.5 3.5 0 0 1 7 0v3", "M12 15v2"])}
      {sym("icon-eye", ["M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z", "M12 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6z"])}
    </defs>
  );
}

const Use = ({ id, x, y, size, className }) => (
  <use href={`#${id}`} x={x} y={y} width={size} height={size} className={className} />
);

// Three strokes give a cable some depth: a dark casing, the coloured core, a thin shine.
function Cable({ id, a, b, state }) {
  const d = `M${a.x},${a.y} L${b.x},${b.y}`;
  return (
    <g id={id} className={`cable cable-${state}`}>
      <path d={d} className="cable-casing" />
      <path d={d} className="cable-core" />
      <path d={d} className="cable-shine" />
    </g>
  );
}

function Tag({ x, y, text, cls }) {
  const w = text.length * CH + 20;
  return (
    <g className={`tag ${cls}`}>
      <rect x={x - w / 2} y={y - 17} width={w} height={32} rx={8} className="tag-bg" />
      <text x={x} y={y + 6} textAnchor="middle" className="tag-text">{text}</text>
    </g>
  );
}

function Cables({ snap, geo }) {
  const { toGateway, toAttacker, victimSide } = linkStates(snap);
  const { port, junction } = geo;
  return (
    <g id="layer-links">
      {port.victim && <Cable id="link-victim-junction" a={port.victim} b={junction} state={victimSide} />}
      {port.gateway && <Cable id="link-junction-gateway" a={junction} b={port.gateway} state={toGateway} />}
      {port.attacker && <Cable id="link-junction-attacker" a={junction} b={port.attacker} state={toAttacker} />}
      <circle cx={junction.x} cy={junction.y} r={8} className={`junction cable-${victimSide}`} />
    </g>
  );
}

// Tags cross the attacker's drop cable, kept clear of the victim's plate.
function Tags({ snap, geo }) {
  const { toGateway, toAttacker } = linkStates(snap);
  const { port, junction } = geo;
  const midDrop = (junction.y + (port.attacker ? port.attacker.y : junction.y)) / 2;
  const tagX = (text) => Math.max(junction.x, (port.victim ? port.victim.x : 0) + (text.length * CH + 20) / 2 + 10);
  const drop = toAttacker === "intercepted" ? ["INTERCEPTED (not forwarded)", "tag-intercepted"]
    : toAttacker === "poisoned" ? ["POISONED", "tag-poisoned"] : null;
  return (
    <g id="layer-tags">
      {drop && <Tag x={tagX(drop[0])} y={midDrop} text={drop[0]} cls={drop[1]} />}
      {toGateway === "bypassed" && port.gateway && (
        <Tag x={(junction.x + port.gateway.x) / 2} y={BUS_Y - 36} text="bypassed" cls="tag-bypassed" />
      )}
    </g>
  );
}

function HostNode({ host, p, reveal, described, lit }) {
  const isYou = host.name === "attacker";
  const known = knows(reveal, host.name);
  const x = p.x - NODE_W / 2;
  const y = p.y - NODE_H / 2;
  const tx = x + 74;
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
      <ellipse cx={p.x} cy={y + NODE_H + 12} rx={NODE_W * 0.46} ry={8} className="node-shadow" />
      <rect x={x} y={y + 6} width={NODE_W} height={NODE_H} rx={12} className="node-base" />
      <rect x={x} y={y} width={NODE_W} height={NODE_H} rx={12} className="node-plate" />
      <path d={`M${x + 12},${y + 2.5} H${x + NODE_W - 12}`} className="node-bevel" />
      <Use id={ICON[host.name] || "icon-laptop"} x={x + 12} y={y + 20} size={50} className="node-icon" />
      <text x={tx} y={y + 30} className="node-role">{isYou ? "YOU" : host.role}</text>
      <text x={tx} y={y + 57} className="node-addr">{known ? host.ip : "IP ?"}</text>
      <text x={tx} y={y + 82} className="node-addr">{known ? shortMacs(host.mac) : "MAC ?"}</text>
      {/* The worked example's highlight: a drawn outline, not only a colour. */}
      {lit && <rect x={x - 10} y={y - 10} width={NODE_W + 20} height={NODE_H + 26} rx={18} className="spot-ring" />}
    </g>
  );
}

// ARP card (teaching view). Before arp-scan it says "scan to discover" and holds no rows.
function ArpCard({ host, p, reveal, ownerOfIp, lit }) {
  const hidden = !knows(reveal, host.name);
  const rows = hidden || !host.arp.length ? [null] : host.arp;
  const h = BADGE_HEAD + rows.length * ROW_H + 8;
  let x;
  let y;
  if (p.badge === "above-left") { x = p.x - NODE_W / 2; y = p.y - NODE_H / 2 - 12 - h; }
  else if (p.badge === "above-right") { x = p.x + NODE_W / 2 - BADGE_W; y = p.y - NODE_H / 2 - 12 - h; }
  else { x = p.x + NODE_W / 2 + 20; y = p.y - NODE_H / 2 - 6; }

  const changed = !hidden && host.arp.some((r) => r.changed);
  const chipW = 7 * CH + 16;
  return (
    <g id={`badge-${host.name}`} className={"badge" + (changed ? " badge-changed" : "") + (lit ? " lit" : "")}>
      {lit && <rect x={x - 8} y={y - 8} width={BADGE_W + 16} height={h + 16} rx={14} className="spot-ring" />}
      <rect x={x} y={y} width={BADGE_W} height={h} rx={10} className="badge-box" />
      <text x={x + 12} y={y + 24} className="badge-title">
        {host.name === "attacker" ? "your ARP table" : `${host.name}'s ARP table`}
      </text>
      {changed && (
        <>
          <rect x={x + BADGE_W - chipW - 8} y={y + 6} width={chipW} height={24} rx={6} className="chip-bg" />
          <text x={x + BADGE_W - chipW / 2 - 8} y={y + 24} textAnchor="middle" className="chip-text">UPDATED</text>
        </>
      )}
      {rows.map((row, i) => {
        const ry = y + BADGE_HEAD + i * ROW_H;
        if (row === null) {
          return (
            <text key="empty" x={x + 12} y={ry + 22} className="badge-empty">
              {hidden ? "scan to discover" : "(empty)"}
            </text>
          );
        }
        const owner = row.owner || "nobody";
        const wrong = ownerOfIp[row.ip] !== undefined && ownerOfIp[row.ip] !== row.owner;
        return (
          <g key={row.ip}>
            {row.changed && (
              <rect x={x + 4} y={ry + 1} width={BADGE_W - 8} height={ROW_H - 2} rx={5} className="row-changed" />
            )}
            <text x={x + 14} y={ry + 22} className="badge-row">
              <tspan>{`${row.ip} → ${shortMacs(row.mac)} `}</tspan>
              <tspan className={wrong ? "owner-bad" : "owner"}>{wrong ? `${owner}!` : owner}</tspan>
            </text>
            {row.locked && <Use id="icon-lock" x={x + BADGE_W - 36} y={ry + 3} size={24} className="lock-icon" />}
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
  const y = p.y - 18;
  const w = 42 + text.length * CH + 12;
  return (
    <g id="captured-counter" className={"counter" + (count > 0 ? " counter-hit" : "") + (lit ? " lit" : "")}>
      {lit && <rect x={x - 8} y={y - 8} width={w + 16} height={52} rx={14} className="spot-ring" />}
      <rect x={x} y={y} width={w} height={36} rx={10} className="badge-box" />
      <Use id="icon-eye" x={x + 12} y={y + 7} size={22} className="eye-icon" />
      <text x={x + 42} y={y + 25} className="badge-extra">{text}</text>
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
