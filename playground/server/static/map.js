// Network map: draws hosts, links and ARP-table badges from a snapshot.
// Exposes window.renderMap(snapshot) and window.mapGeometry (host centres, for animation).
"use strict";

(function () {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const VIEW_H = 410;
  const NODE_W = 140;
  const NODE_H = 60;
  const BADGE_W = 300;
  const ROW_H = 18;
  const BADGE_HEAD = 22;
  const GAP = 8;

  function svg(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function drawLink(root, link, pos) {
    const a = pos[link.a];
    const b = pos[link.b];
    const g = svg("g", { id: `link-${link.a}-${link.b}`, class: `link-group state-${link.state}` });
    g.appendChild(svg("line", {
      x1: a.x, y1: a.y, x2: b.x, y2: b.y, class: `link link-${link.state}`,
    }));
    if (link.label) {
      const mx = (a.x + b.x) / 2;
      const my = (a.y + b.y) / 2;
      const w = link.label.length * 7.2 + 16;
      g.appendChild(svg("rect", {
        x: mx - w / 2, y: my - 12, width: w, height: 22, rx: 11, class: `link-label-bg link-label-${link.state}`,
      }));
      g.appendChild(svg("text", { x: mx, y: my + 3, class: "link-label", "text-anchor": "middle" }, link.label));
    }
    root.appendChild(g);
  }

  function drawHost(root, host) {
    const g = svg("g", { id: `node-${host.name}`, class: `node node-${host.name}` });
    const x = host.x - NODE_W / 2;
    const y = host.y - NODE_H / 2;
    g.appendChild(svg("rect", { x, y, width: NODE_W, height: NODE_H, rx: 8, class: "node-box" }));
    g.appendChild(svg("text", { x: host.x, y: y + 18, class: "node-role", "text-anchor": "middle" }, host.role));
    g.appendChild(svg("text", { x: host.x, y: y + 35, class: "node-ip", "text-anchor": "middle" }, host.ip));
    g.appendChild(svg("text", { x: host.x, y: y + 51, class: "node-mac", "text-anchor": "middle" }, host.mac));
    root.appendChild(g);
  }

  function drawBadge(root, host, extraLine) {
    const rows = host.arp.length ? host.arp : [null];
    const lines = rows.length + (extraLine ? 1 : 0);
    const h = BADGE_HEAD + lines * ROW_H + 6;
    // Hosts in the top half get their badge above them, the rest below, so badges never sit on links.
    const above = host.y < VIEW_H / 2;
    const x = host.x - BADGE_W / 2;
    const y = above ? host.y - NODE_H / 2 - GAP - h : host.y + NODE_H / 2 + GAP;

    const g = svg("g", { id: `badge-${host.name}`, class: "badge" });
    g.appendChild(svg("rect", { x, y, width: BADGE_W, height: h, rx: 6, class: "badge-box" }));
    g.appendChild(svg("text", { x: x + 8, y: y + 15, class: "badge-title" }, `${host.name}'s ARP table`));

    rows.forEach((row, i) => {
      const ry = y + BADGE_HEAD + i * ROW_H;
      if (row === null) {
        g.appendChild(svg("text", { x: x + 8, y: ry + 13, class: "badge-empty" }, "(empty)"));
        return;
      }
      if (row.changed) {
        g.appendChild(svg("rect", {
          x: x + 3, y: ry, width: BADGE_W - 6, height: ROW_H, rx: 3, class: "row-changed",
        }));
      }
      const owner = row.owner || "nobody";
      const ownerCls = isWrongOwner(row) ? "owner-bad" : "owner";
      const t = svg("text", { x: x + 8, y: ry + 13, class: "badge-row" });
      t.appendChild(svg("tspan", {}, `${row.ip} → ${row.mac} `));
      t.appendChild(svg("tspan", { class: ownerCls }, `(${owner})`));
      if (row.locked) t.appendChild(svg("tspan", { class: "locked" }, " 🔒"));
      g.appendChild(t);
    });

    if (extraLine) {
      const ry = y + BADGE_HEAD + rows.length * ROW_H;
      g.appendChild(svg("text", { x: x + 8, y: ry + 13, class: "badge-extra" }, extraLine));
    }
    root.appendChild(g);
  }

  // An entry is wrong (spoofed) when the MAC it holds is not the MAC of the host that owns the IP.
  let ownerOfIp = {};
  function isWrongOwner(row) {
    return ownerOfIp[row.ip] !== undefined && ownerOfIp[row.ip] !== row.owner;
  }

  function renderMap(snap) {
    const root = document.getElementById("map");
    const pos = {};
    ownerOfIp = {};
    for (const h of snap.hosts) {
      pos[h.name] = { x: h.x, y: h.y };
      ownerOfIp[h.ip] = h.name;
    }
    window.mapGeometry = pos;

    const layers = {
      links: svg("g", { id: "layer-links" }),
      nodes: svg("g", { id: "layer-nodes" }),
      badges: svg("g", { id: "layer-badges" }),
      packets: svg("g", { id: "layer-packets" }),
    };
    for (const link of snap.links) drawLink(layers.links, link, pos);
    for (const host of snap.hosts) {
      drawHost(layers.nodes, host);
      const extra = host.name === "attacker" ? `captured packets: ${snap.captured_count}` : null;
      drawBadge(layers.badges, host, extra);
    }
    root.classList.toggle("defence-on", !!snap.defence);
    root.replaceChildren(layers.links, layers.nodes, layers.badges, layers.packets);
  }

  // ----- packet animation ---------------------------------------------------

  const TRAVEL_MS = 900;
  const MARK_MS = 700;
  const OUTCOME_MARK = {
    accepted: { text: "✓ accepted", cls: "mark-ok" },
    delivered: { text: "✓ delivered", cls: "mark-ok" },
    rejected: { text: "✗ rejected", cls: "mark-bad" },
    ignored: { text: "ignored", cls: "mark-bad" },
    intercepted: { text: "captured (not forwarded)", cls: "mark-captured" },
  };

  function reducedMotion() {
    return window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  }

  // Resolves after ``ms`` even if animation frames are paused (e.g. a hidden tab).
  function tween(ms, onFrame) {
    return new Promise((resolve) => {
      let done = false;
      const start = performance.now();
      const finish = () => {
        if (done) return;
        done = true;
        onFrame(1);
        resolve();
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

  // Move one dot from ``anim.from`` to ``anim.to``, then show the outcome at the destination.
  async function animatePacket(anim) {
    const layer = document.getElementById("layer-packets");
    const pos = window.mapGeometry || {};
    const a = pos[anim.from];
    const b = pos[anim.to];
    if (!layer || !a || !b) return;

    const g = svg("g", { class: `packet packet-${anim.kind}` });
    const dot = svg("circle", { r: 9, cx: a.x, cy: a.y, class: "packet-dot" });
    const label = svg("text", { x: a.x, y: a.y - 16, class: "packet-label", "text-anchor": "middle" }, anim.label);
    g.append(dot, label);
    layer.appendChild(g);

    if (!reducedMotion()) {
      await tween(TRAVEL_MS, (t) => {
        const k = ease(t);
        const x = a.x + (b.x - a.x) * k;
        const y = a.y + (b.y - a.y) * k;
        dot.setAttribute("cx", x);
        dot.setAttribute("cy", y);
        label.setAttribute("x", x);
        label.setAttribute("y", y - 16);
      });
    }
    g.remove();

    const mark = OUTCOME_MARK[anim.outcome];
    if (mark) {
      // Put the mark on the side of the host away from its ARP badge.
      const my = b.y < VIEW_H / 2 ? b.y + NODE_H / 2 + 20 : b.y - NODE_H / 2 - 10;
      const m = svg("text", { x: b.x, y: my, class: `packet-mark ${mark.cls}`, "text-anchor": "middle" }, mark.text);
      layer.appendChild(m);
      await wait(MARK_MS);
      m.remove();
    }
  }

  // Play animations one after another. Resolves when the last one has finished.
  async function animatePackets(animations) {
    for (const anim of animations || []) await animatePacket(anim);
  }

  window.renderMap = renderMap;
  window.animatePackets = animatePackets;
})();
