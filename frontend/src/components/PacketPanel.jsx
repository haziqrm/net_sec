// Packet panel: every frame your network card saw, oldest first: ARP broadcasts, what was
// sent to you and what you sent. A frame meant for someone else says what you did with it.
// The payload of an encrypted frame is not shown.
import { useLayoutEffect, useRef } from "react";
import Mark from "./Mark.jsx";
import { Hexagon } from "./PixelIcons.jsx";

/** @param {{frame: import("../types").Frame}} props */
function Row({ frame: f }) {
  return (
    <tr className={[f.broadcast && "is-broadcast", f.fate && "is-taken", f.encrypted && "is-encrypted"].filter(Boolean).join(" ")}>
      <td>{f.n}</td>
      <td>{f.src}</td>
      <td>{f.broadcast ? <span className="chip">broadcast</span> : f.dst}</td>
      <td>{f.type}</td>
      <td className="packet-payload">
        {f.encrypted ? <span className="packet-locked"><Mark name="lock" />encrypted</span> : f.payload}
        {f.fate && <> <span className={`packet-fate fate-${f.fate}`}>{f.fate}</span></>}
      </td>
    </tr>
  );
}

/** @param {{frames: import("../types").Frame[]}} props */
export default function PacketPanel({ frames }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    if (ref.current) ref.current.scrollTop = ref.current.scrollHeight;
  }, [frames]);
  return (
    <section id="packet-panel" className="panel plate packet-panel" aria-label="Packets your machine saw">
      <div className="panel-head">
        <Hexagon />
        <h2>Packets you see</h2>
      </div>
      {/* Focusable, so it can be scrolled from the keyboard. */}
      <div className="packet-scroll" ref={ref} tabIndex={0} role="group" aria-label="Packet list">
        <table id="packets">
          <thead><tr><th>#</th><th>From</th><th>To</th><th>Type</th><th>Payload</th></tr></thead>
          <tbody>{frames.map((f) => <Row key={f.n} frame={f} />)}</tbody>
        </table>
        {!frames.length && <p className="packet-empty">Nothing yet. Traffic between other machines does not reach you.</p>}
      </div>
    </section>
  );
}
