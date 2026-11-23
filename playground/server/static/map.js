// Network map: draws hosts, cables and ARP-table cards from a snapshot.
// Exposes window.renderMap(snapshot, reveal) and window.animatePackets(animations).
//
// The hosts share one cable (a bus): the victim and the gateway sit on it, and the
// attacker's drop cable joins it at a junction between them. Every text size here is
// in SVG units; the viewBox is small enough that the smallest text (21 units) is at
// least 13px on screen at 1280x720, even with the briefing drawer open.
//
// MACs on the map are always short ("..:09"). Full MACs appear only in the terminal.
"use strict";

(function () {
  const SVG_NS = "http://www.w3.org/2000/svg";
  const VIEW_W = 820;
  const VIEW_H = 390;

  const NODE_W = 196;
  const NODE_H = 92;
  const BADGE_W = 350;
  const ROW_H = 30;
  const BADGE_HEAD = 32;
  const CH = 12.6; // width of one character of 21-unit monospace text

  // Plate centres for the level's hosts. Victim left, gateway right, attacker below.
  const PLACES = {
    victim: { x: 118, y: 166, badge: "above-left" },
    gateway: { x: 702, y: 166, badge: "above-right" },
    attacker: { x: 318, y: 300, badge: "right" },
  };
  const BUS_Y = 166;

  const ICON = { victim: "icon-laptop", gateway: "icon-router", attacker: "icon-hood" };

  function svg(tag, attrs, text) {
    const node = document.createElementNS(SVG_NS, tag);
    for (const [k, v] of Object.entries(attrs || {})) node.setAttribute(k, v);
    if (text !== undefined && text !== null) node.textContent = text;
    return node;
  }

  function use(id, x, y, size, cls) {
    return svg("use", { href: `#${id}`, x, y, width: size, height: size, class: cls || "" });
  }

  // "aa:aa:aa:aa:aa:09" -> "..:09", also inside longer text.
  const MAC_RE = /\b(?:[0-9a-f]{2}:){5}([0-9a-f]{2})\b/gi;
  function shortMacs(text) {
    return String(text).replace(MAC_RE, "..:$1");
  }

  // ----- icons (drawn once, used by reference) --------------------------------

  function defs() {
    const d = svg("defs");
    const sym = (id, paths) => {
      const s = svg("symbol", { id, viewBox: "0 0 24 24" });
      for (const p of paths) s.appendChild(svg("path", { d: p }));
      d.appendChild(s);
    };
    sym("icon-laptop", ["M4 5h16v10H4z", "M2 18h20l-2 2H4z", "M7 8h6"]);
    sym("icon-router", [
      "M3 13h18v6H3z", "M7 16h.01M11 16h.01", "M8 13l-2-6M16 13l2-6",
      "M9 5a5 5 0 0 1 6 0M7 3a8 8 0 0 1 10 0",
    ]);
    sym("icon-hood", [
      "M12 2C7 2 4 6 4 11v9h16v-9c0-5-3-9-8-9z",
      "M8 12c0-2.5 1.8-4.5 4-4.5s4 2 4 4.5v3H8z",
      "M10 12.5h.01M14 12.5h.01",
    ]);
    sym("icon-lock", ["M6 11h12v9H6z", "M8.5 11V8a3.5 3.5 0 0 1 7 0v3", "M12 15v2"]);
    sym("icon-eye", ["M2 12s4-7 10-7 10 7 10 7-4 7-10 7S2 12 2 12z", "M12 9a3 3 0 1 0 0 6 3 3 0 1 0 0-6z"]);
    return d;
  }

  // ----- geometry -------------------------------------------------------------

  let geo = null; // set by renderMap, used by the packet animation

  function geometry(hosts) {
    const pos = {};
    for (const h of hosts) {
      const p = PLACES[h.name] || { x: h.x, y: h.y, badge: "right" };
      pos[h.name] = { ...p };
    }
    const att = pos.attacker || { x: VIEW_W / 2, y: VIEW_H - 60 };
    const junction = { x: att.x, y: BUS_Y };
    // Where each host's cable meets its plate.
    const port = {};
    for (const [name, p] of Object.entries(pos)) {
      if (name === "attacker") port[name] = { x: p.x, y: p.y - NODE_H / 2 };
      else if (p.x < junction.x) port[name] = { x: p.x + NODE_W / 2, y: BUS_Y };
      else port[name] = { x: p.x - NODE_W / 2, y: BUS_Y };
    }
    return { pos, junction, port };
  }

  // ----- cables ---------------------------------------------------------------

  // Three strokes give a cable some depth: a dark casing, the coloured core, a thin shine.
  function cable(root, id, a, b, state) {
    const g = svg("g", { id, class: `cable cable-${state}` });
    const d = `M${a.x},${a.y} L${b.x},${b.y}`;
    g.appendChild(svg("path", { d, class: "cable-casing" }));
    g.appendChild(svg("path", { d, class: "cable-core" }));
    g.appendChild(svg("path", { d, class: "cable-shine" }));
    root.appendChild(g);
  }

  function tag(root, x, y, text, cls) {
    const w = text.length * CH + 20;
    const g = svg("g", { class: `tag ${cls}` });
    g.appendChild(svg("rect", { x: x - w / 2, y: y - 17, width: w, height: 32, rx: 8, class: "tag-bg" }));
    g.appendChild(svg("text", { x, y: y + 6, "text-anchor": "middle", class: "tag-text" }, text));
    root.appendChild(g);
  }

  function drawCables(root, snap, g) {
    const state = {};
    for (const l of snap.links) state[`${l.a}-${l.b}`] = l.state;
    const toGateway = state["victim-gateway"] || "normal";
    const toAttacker = state["victim-attacker"] || "idle";
    const { port, junction } = g;
    // The victim's side of the bus carries its traffic wherever that traffic now goes.
    const victimSide = toAttacker === "idle" ? toGateway : toAttacker;
    if (port.victim) cable(root, "link-victim-junction", port.victim, junction, victimSide);
    if (port.gateway) cable(root, "link-junction-gateway", junction, port.gateway, toGateway);
    if (port.attacker) cable(root, "link-junction-attacker", junction, port.attacker, toAttacker);
    root.appendChild(svg("circle", { cx: junction.x, cy: junction.y, r: 8, class: `junction cable-${victimSide}` }));

    // Tags cross the attacker's drop cable, kept clear of the victim's plate.
    const midDrop = (junction.y + (port.attacker ? port.attacker.y : junction.y)) / 2;
    const tagX = (text) => Math.max(junction.x, (port.victim ? port.victim.x : 0) + (text.length * CH + 20) / 2 + 10);
    const dropTag = toAttacker === "intercepted" ? ["INTERCEPTED (not forwarded)", "tag-intercepted"]
      : toAttacker === "poisoned" ? ["POISONED", "tag-poisoned"] : null;
    if (dropTag) tag(root, tagX(dropTag[0]), midDrop, dropTag[0], dropTag[1]);
    if (toGateway === "bypassed" && port.gateway) {
      tag(root, (junction.x + port.gateway.x) / 2, BUS_Y - 36, "bypassed", "tag-bypassed");
    }
  }

  // ----- hosts ----------------------------------------------------------------

  function drawHost(root, host, p, reveal) {
    const isYou = host.name === "attacker";
    const known = isYou ? reveal.self : reveal.scan;
    const x = p.x - NODE_W / 2;
    const y = p.y - NODE_H / 2;
    // Focusable so the details tooltip works from the keyboard. The name holds no addresses.
    const g = svg("g", {
      id: `node-${host.name}`, class: `node node-${host.name}`, tabindex: 0,
      "data-host": host.name, "aria-label": isYou ? "your host (you)" : `${host.role} host`,
    });
    g.appendChild(svg("ellipse", { cx: p.x, cy: y + NODE_H + 12, rx: NODE_W * 0.46, ry: 8, class: "node-shadow" }));
    g.appendChild(svg("rect", { x, y: y + 6, width: NODE_W, height: NODE_H, rx: 12, class: "node-base" }));
    g.appendChild(svg("rect", { x, y, width: NODE_W, height: NODE_H, rx: 12, class: "node-plate" }));
    g.appendChild(svg("path", { d: `M${x + 12},${y + 2.5} H${x + NODE_W - 12}`, class: "node-bevel" }));
    g.appendChild(use(ICON[host.name] || "icon-laptop", x + 12, y + 20, 50, "node-icon"));

    const tx = x + 74;
    const role = isYou ? "YOU" : host.role;
    g.appendChild(svg("text", { x: tx, y: y + 30, class: "node-role" }, role));
    g.appendChild(svg("text", { x: tx, y: y + 57, class: "node-addr" }, known ? host.ip : "IP ?"));
    g.appendChild(svg("text", { x: tx, y: y + 82, class: "node-addr" }, known ? shortMacs(host.mac) : "MAC ?"));
    root.appendChild(g);
  }

  // ----- ARP cards (teaching view) -------------------------------------------

  function drawBadge(root, host, p, reveal, ownerOfIp, extraLine) {
    const hidden = host.name !== "attacker" && !reveal.scan;
    const rows = hidden || !host.arp.length ? [null] : host.arp;
    const lines = rows.length + (extraLine ? 1 : 0);
    const h = BADGE_HEAD + lines * ROW_H + 8;
    let x;
    let y;
    if (p.badge === "above-left") { x = p.x - NODE_W / 2; y = p.y - NODE_H / 2 - 12 - h; }
    else if (p.badge === "above-right") { x = p.x + NODE_W / 2 - BADGE_W; y = p.y - NODE_H / 2 - 12 - h; }
    else { x = p.x + NODE_W / 2 + 20; y = p.y - NODE_H / 2 - 6; }

    const changed = !hidden && host.arp.some((r) => r.changed);
    const g = svg("g", { id: `badge-${host.name}`, class: "badge" + (changed ? " badge-changed" : "") });
    g.appendChild(svg("rect", { x, y, width: BADGE_W, height: h, rx: 10, class: "badge-box" }));
    const title = host.name === "attacker" ? "your ARP table" : `${host.name}'s ARP table`;
    g.appendChild(svg("text", { x: x + 12, y: y + 24, class: "badge-title" }, title));
    if (changed) {
      const w = 7 * CH + 16;
      g.appendChild(svg("rect", { x: x + BADGE_W - w - 8, y: y + 6, width: w, height: 24, rx: 6, class: "chip-bg" }));
      g.appendChild(svg("text", { x: x + BADGE_W - w / 2 - 8, y: y + 24, "text-anchor": "middle", class: "chip-text" }, "UPDATED"));
    }

    rows.forEach((row, i) => {
      const ry = y + BADGE_HEAD + i * ROW_H;
      if (row === null) {
        const text = hidden ? "scan to discover" : "(empty)";
        g.appendChild(svg("text", { x: x + 12, y: ry + 22, class: "badge-empty" }, text));
        return;
      }
      if (row.changed) {
        g.appendChild(svg("rect", { x: x + 4, y: ry + 1, width: BADGE_W - 8, height: ROW_H - 2, rx: 5, class: "row-changed" }));
        g.appendChild(svg("rect", { x: x + 4, y: ry + 1, width: 5, height: ROW_H - 2, rx: 2, class: "row-changed-bar" }));
      }
      const owner = row.owner || "nobody";
      const wrong = ownerOfIp[row.ip] !== undefined && ownerOfIp[row.ip] !== row.owner;
      const t = svg("text", { x: x + 14, y: ry + 22, class: "badge-row" });
      t.appendChild(svg("tspan", {}, `${row.ip} → ${shortMacs(row.mac)} `));
      t.appendChild(svg("tspan", { class: wrong ? "owner-bad" : "owner" }, wrong ? `${owner}!` : owner));
      g.appendChild(t);
      if (row.locked) {
        g.appendChild(use("icon-lock", x + BADGE_W - 36, ry + 3, 24, "lock-icon"));
      }
    });

    if (extraLine) {
      const ry = y + BADGE_HEAD + rows.length * ROW_H;
      g.appendChild(use("icon-eye", x + 12, ry + 4, 22, "eye-icon"));
      g.appendChild(svg("text", { x: x + 42, y: ry + 22, class: "badge-extra" }, extraLine));
    }
    root.appendChild(g);
  }

  // ----- render ---------------------------------------------------------------

  // ``reveal`` says what the student has discovered: {self: ran ip addr, scan: ran arp-scan}.
  // Left out (replays, worked example), everything is shown.
  function renderMap(snap, reveal) {
    const shown = reveal || { self: true, scan: true };
    const root = document.getElementById("map");
    root.setAttribute("viewBox", `0 0 ${VIEW_W} ${VIEW_H}`);
    geo = geometry(snap.hosts);
    window.mapGeometry = geo.pos;

    const ownerOfIp = {};
    for (const h of snap.hosts) ownerOfIp[h.ip] = h.name;

    const layers = {
      cables: svg("g", { id: "layer-links" }),
      nodes: svg("g", { id: "layer-nodes" }),
      badges: svg("g", { id: "layer-badges" }),
      tags: svg("g", { id: "layer-tags" }),
      packets: svg("g", { id: "layer-packets" }),
    };
    drawCables(layers.cables, snap, geo);
    // tags sit above the nodes so a long label is never hidden behind a plate
    for (const t of [...layers.cables.querySelectorAll(".tag")]) layers.tags.appendChild(t);
    for (const host of snap.hosts) {
      const p = geo.pos[host.name];
      drawHost(layers.nodes, host, p, shown);
      const extra = host.name === "attacker" ? `captured: ${snap.captured_count}` : null;
      drawBadge(layers.badges, host, p, shown, ownerOfIp, extra);
    }
    root.classList.toggle("defence-on", !!snap.defence);
    root.replaceChildren(defs(), layers.cables, layers.nodes, layers.badges, layers.tags, layers.packets);
    last = { snap, reveal: shown };
    tip.refresh();
  }

  let last = null; // the snapshot and reveal the map was last drawn from

  // ----- host details tooltip -------------------------------------------------
  // An HTML element outside the SVG, so it survives the map being redrawn. Its
  // content is built only from what the student has discovered: nothing hidden is
  // ever put into the page, not even as hidden text or attributes.

  const IFACE = "eth0"; // as printed by ip addr

  function div(cls, text) {
    const d = document.createElement("div");
    if (cls) d.className = cls;
    if (text !== undefined) d.textContent = text;
    return d;
  }

  function field(label, value) {
    const row = div("tip-field");
    row.append(div("tip-label", label), div("tip-value", value));
    return row;
  }

  function arpList(host, ownerKnown, ownerOfIp) {
    const box = div("tip-arp");
    if (!host.arp.length) {
      box.appendChild(div("tip-empty", "(empty)"));
      return box;
    }
    for (const row of host.arp) {
      const owner = ownerKnown && row.owner ? ` (${row.owner})` : "";
      const wrong = ownerOfIp[row.ip] !== undefined && ownerOfIp[row.ip] !== row.owner;
      const line = div("tip-row" + (wrong ? " tip-wrong" : ""), `${row.ip} → ${row.mac}${owner}`);
      if (row.locked) line.appendChild(Object.assign(document.createElement("span"), { className: "tip-lock", textContent: " locked" }));
      box.appendChild(line);
    }
    return box;
  }

  function tipContent(name) {
    const host = last.snap.hosts.find((h) => h.name === name);
    const isYou = name === "attacker";
    const known = isYou ? last.reveal.self : last.reveal.scan;
    const out = [div("tip-title", isYou ? "YOU" : host.role)];
    if (!known) {
      out.push(div("tip-note", isYou ? "Your address isn't known yet." : "Not discovered yet."));
      out.push(div("tip-hint", isYou ? "Try ip addr." : "Try arp-scan -l."));
      return out;
    }
    const ownerOfIp = {};
    for (const h of last.snap.hosts) ownerOfIp[h.ip] = h.name;
    out.push(field("role", host.role));
    if (isYou) out.push(field("interface", IFACE));
    out.push(field("IP", host.ip), field("MAC", host.mac));
    if (isYou) {
      out.push(div("tip-head", "your ARP table"));
      out.push(arpList(host, last.reveal.scan, ownerOfIp));
      out.push(field("captured", `${last.snap.captured_count} packet${last.snap.captured_count === 1 ? "" : "s"}`));
    } else {
      out.push(div("tip-head", "ARP table [teaching view]"));
      out.push(arpList(host, true, ownerOfIp));
    }
    return out;
  }

  const tip = {
    host: null, // which host the tooltip is for
    via: null, // "hover", "focus" or "tap"

    el() { return document.getElementById("map-tip"); },
    node(name) { return document.getElementById(`node-${name}`); },

    open(name, via) {
      if (!last || !this.node(name)) return;
      if (this.host && this.host !== name && this.node(this.host)) this.node(this.host).removeAttribute("aria-describedby");
      this.host = name;
      this.via = via;
      this.refresh();
    },

    close() {
      const el = this.el();
      if (this.host && this.node(this.host)) this.node(this.host).removeAttribute("aria-describedby");
      this.host = null;
      this.via = null;
      if (el) { el.hidden = true; el.replaceChildren(); }
    },

    // Rebuild from the latest snapshot; called after every redraw.
    refresh() {
      const el = this.el();
      if (!el || !this.host) return;
      const node = this.node(this.host);
      if (!node || !last) { this.close(); return; }
      node.setAttribute("aria-describedby", "map-tip");
      if (this.via === "focus" && document.activeElement === document.body) node.focus({ preventScroll: true });
      el.replaceChildren(...tipContent(this.host));
      el.hidden = false;
      this.place(node, el);
    },

    // Beside the host, inside the map area, clear of the briefing drawer.
    place(node, el) {
      const wrap = el.parentElement.getBoundingClientRect();
      const n = node.getBoundingClientRect();
      const drawer = document.getElementById("briefing-drawer");
      let minX = 4;
      if (drawer && !drawer.classList.contains("closed") && getComputedStyle(drawer).position === "absolute") {
        minX = drawer.getBoundingClientRect().right - wrap.left + 8;
      }
      const maxX = wrap.width - el.offsetWidth - 4;
      const right = n.right - wrap.left + 10;
      const left = n.left - wrap.left - el.offsetWidth - 10;
      let x = right <= maxX ? right : left >= minX ? left : Math.min(maxX, Math.max(minX, n.left - wrap.left));
      x = Math.max(minX, Math.min(x, maxX));
      let y = n.top - wrap.top;
      y = Math.max(4, Math.min(y, wrap.height - el.offsetHeight - 4));
      el.style.left = `${x}px`;
      el.style.top = `${y}px`;
    },
  };

  function hostOf(target) {
    const g = target && target.closest ? target.closest("#map .node") : null;
    return g ? g.getAttribute("data-host") : null;
  }

  function wireTooltip() {
    const wrap = document.querySelector(".map-wrap");
    if (!wrap) return;
    let lastPointer = "mouse";
    wrap.addEventListener("pointerdown", (e) => { lastPointer = e.pointerType; });
    wrap.addEventListener("pointerover", (e) => {
      if (e.pointerType === "touch") return;
      const name = hostOf(e.target);
      if (name && tip.via !== "tap" && tip.via !== "focus") tip.open(name, "hover");
    });
    wrap.addEventListener("pointerout", (e) => {
      if (tip.via !== "hover") return;
      const from = hostOf(e.target);
      const to = hostOf(e.relatedTarget);
      if (from && from !== to) tip.close();
    });
    wrap.addEventListener("focusin", (e) => {
      const name = hostOf(e.target);
      if (name && lastPointer !== "touch") tip.open(name, "focus");
    });
    wrap.addEventListener("focusout", (e) => {
      if (tip.via === "focus" && hostOf(e.target) && !hostOf(e.relatedTarget)) {
        // A redraw removes the focused node; keep the tooltip and let refresh() refocus.
        if (e.target.isConnected) tip.close();
      }
    });
    wrap.addEventListener("click", (e) => {
      const name = hostOf(e.target);
      if (lastPointer !== "touch") return;
      if (!name || (tip.host === name && tip.via === "tap")) tip.close();
      else tip.open(name, "tap");
    });
    document.addEventListener("pointerdown", (e) => {
      if (tip.via === "tap" && !wrap.contains(e.target)) tip.close();
    });
    document.addEventListener("keydown", (e) => {
      if (e.key === "Escape" && tip.host) tip.close();
    });
  }
  wireTooltip();

  // ----- packet animation ---------------------------------------------------

  const TRAVEL_MS = 1000;
  const MARK_MS = 700;
  const OUTCOME_MARK = {
    accepted: { text: "✓ accepted", cls: "mark-ok" },
    delivered: { text: "✓ delivered", cls: "mark-ok" },
    rejected: { text: "✗ rejected", cls: "mark-bad" },
    ignored: { text: "✗ ignored", cls: "mark-bad" },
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

  // A point ``k`` (0..1) of the way along a polyline.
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

  // Where an outcome mark goes: beside the host, clear of its plate and its ARP card.
  function markSpot(name) {
    const p = geo.pos[name];
    if (name === "attacker") return { x: p.x - NODE_W / 2 - 14, y: p.y + 8, anchor: "end" };
    return { x: p.x, y: p.y + NODE_H / 2 + 30, anchor: "middle" };
  }

  // Move one packet from ``anim.from`` to ``anim.to`` along the cables, then show the outcome.
  async function animatePacket(anim) {
    const layer = document.getElementById("layer-packets");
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
        dot.setAttribute("cx", p.x);
        dot.setAttribute("cy", p.y);
        label.setAttribute("x", Math.min(VIEW_W - 140, Math.max(140, p.x)));
        label.setAttribute("y", p.y - 22);
      });
    }
    g.remove();

    const mark = OUTCOME_MARK[anim.outcome];
    if (mark) {
      const s = markSpot(anim.to);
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

  // Play animations one after another. Resolves when the last one has finished.
  async function animatePackets(animations) {
    for (const anim of animations || []) await animatePacket(anim);
  }

  window.renderMap = renderMap;
  window.animatePackets = animatePackets;
  window.shortMacs = shortMacs;
})();
