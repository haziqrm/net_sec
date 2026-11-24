// Host details tooltip. An HTML element beside the SVG (not inside it), opened by
// hover, keyboard focus or tap, closed by Esc. Its content is built only from what the
// student has discovered: undiscovered values are never put into the page, not even as
// hidden text or attributes. It re-renders from the latest snapshot whenever the map does.
//
// Listeners are attached to the map container (.map-wrap), as on the original page.
// Open/close use flushSync so the tooltip and aria-describedby are in the DOM as soon
// as the focus or key event has been handled.
import { useEffect, useLayoutEffect, useRef } from "react";
import { flushSync } from "react-dom";
import { knows } from "../format.js";

const IFACE = "eth0"; // as printed by ip addr

function Field({ label, value }) {
  return (
    <div className="tip-field">
      <div className="tip-label">{label}</div>
      <div className="tip-value">{value}</div>
    </div>
  );
}

function ArpList({ host, ownerKnown, ownerOfIp }) {
  if (!host.arp.length) {
    return <div className="tip-arp"><div className="tip-empty">(empty)</div></div>;
  }
  return (
    <div className="tip-arp">
      {host.arp.map((row) => {
        const owner = row.owner && ownerKnown(row.owner) ? ` (${row.owner})` : "";
        const wrong = ownerOfIp[row.ip] !== undefined && ownerOfIp[row.ip] !== row.owner;
        return (
          <div key={row.ip} className={"tip-row" + (wrong ? " tip-wrong" : "")}>
            {`${row.ip} → ${row.mac}${owner}`}
            {row.locked && <span className="tip-lock"> locked</span>}
          </div>
        );
      })}
    </div>
  );
}

function TipContent({ snap, reveal, name }) {
  const host = snap.hosts.find((h) => h.name === name);
  if (!host) return null;
  const isYou = name === "attacker";
  const known = knows(reveal, name);
  const title = <div className="tip-title">{isYou ? "YOU" : host.role}</div>;
  if (!known) {
    return (
      <>
        {title}
        <div className="tip-note">{isYou ? "Your address isn't known yet." : "Not discovered yet."}</div>
        <div className="tip-hint">{isYou ? "Try ip addr." : "Try arp-scan -l."}</div>
      </>
    );
  }
  const ownerOfIp = {};
  for (const h of snap.hosts) ownerOfIp[h.ip] = h.name;
  const count = snap.captured_count;
  return (
    <>
      {title}
      <Field label="role" value={host.role} />
      {isYou && <Field label="interface" value={IFACE} />}
      <Field label="IP" value={host.ip} />
      <Field label="MAC" value={host.mac} />
      {isYou ? (
        <>
          <div className="tip-head">your ARP table</div>
          <ArpList host={host} ownerKnown={(o) => knows(reveal, o)} ownerOfIp={ownerOfIp} />
          <Field label="captured" value={`${count} packet${count === 1 ? "" : "s"}`} />
        </>
      ) : (
        <>
          <div className="tip-head">ARP table [teaching view]</div>
          <ArpList host={host} ownerKnown={() => true} ownerOfIp={ownerOfIp} />
        </>
      )}
    </>
  );
}

// Beside the host, inside the map area, clear of the briefing drawer.
function place(el, node) {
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
}

const hostOf = (target) => {
  const g = target && target.closest ? target.closest("#map .node") : null;
  return g ? g.getAttribute("data-host") : null;
};

/**
 * @param {{
 *   snap: import("../types").Snapshot|null, reveal: import("../types").Reveal,
 *   tip: {host: ?string, via: ?string}, setTip: (t: {host: ?string, via: ?string}) => void,
 * }} props
 */
export default function HostTip({ snap, reveal, tip, setTip }) {
  const ref = useRef(null);
  const tipNow = useRef(tip);
  tipNow.current = tip;

  const exists = !!(snap && tip.host && snap.hosts.some((h) => h.name === tip.host));

  // Position after every render that could move the host or change the content.
  useLayoutEffect(() => {
    if (!exists || !ref.current) return;
    const node = document.getElementById(`node-${tip.host}`);
    if (node) place(ref.current, node);
  });

  useEffect(() => {
    const el = ref.current;
    const wrap = el && el.parentElement;
    if (!wrap) return undefined;
    const open = (host, via) => flushSync(() => setTip({ host, via }));
    const close = () => flushSync(() => setTip({ host: null, via: null }));
    let lastPointer = "mouse";

    const onPointerDown = (e) => { lastPointer = e.pointerType; };
    const onOver = (e) => {
      if (e.pointerType === "touch") return;
      const name = hostOf(e.target);
      const via = tipNow.current.via;
      if (name && via !== "tap" && via !== "focus") open(name, "hover");
    };
    const onOut = (e) => {
      if (tipNow.current.via !== "hover") return;
      const from = hostOf(e.target);
      const to = hostOf(e.relatedTarget);
      if (from && from !== to) close();
    };
    const onFocusIn = (e) => {
      const name = hostOf(e.target);
      if (name && lastPointer !== "touch") open(name, "focus");
    };
    const onFocusOut = (e) => {
      if (tipNow.current.via === "focus" && hostOf(e.target) && !hostOf(e.relatedTarget)) close();
    };
    const onClick = (e) => {
      if (lastPointer !== "touch") return;
      const name = hostOf(e.target);
      const t = tipNow.current;
      if (!name || (t.host === name && t.via === "tap")) close();
      else open(name, "tap");
    };
    const onDocPointerDown = (e) => {
      if (tipNow.current.via === "tap" && !wrap.contains(e.target)) close();
    };
    const onKey = (e) => {
      if (e.key === "Escape" && tipNow.current.host) close();
    };

    wrap.addEventListener("pointerdown", onPointerDown);
    wrap.addEventListener("pointerover", onOver);
    wrap.addEventListener("pointerout", onOut);
    wrap.addEventListener("focusin", onFocusIn);
    wrap.addEventListener("focusout", onFocusOut);
    wrap.addEventListener("click", onClick);
    document.addEventListener("pointerdown", onDocPointerDown);
    document.addEventListener("keydown", onKey);
    return () => {
      wrap.removeEventListener("pointerdown", onPointerDown);
      wrap.removeEventListener("pointerover", onOver);
      wrap.removeEventListener("pointerout", onOut);
      wrap.removeEventListener("focusin", onFocusIn);
      wrap.removeEventListener("focusout", onFocusOut);
      wrap.removeEventListener("click", onClick);
      document.removeEventListener("pointerdown", onDocPointerDown);
      document.removeEventListener("keydown", onKey);
    };
  }, [setTip]);

  return (
    <div id="map-tip" className="map-tip" role="tooltip" hidden={!exists} ref={ref}>
      {exists && <TipContent snap={snap} reveal={reveal} name={tip.host} />}
    </div>
  );
}
