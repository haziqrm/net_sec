// Packet panel: every frame your network card saw, oldest first: ARP broadcasts, what was
// sent to you and what you sent. A frame meant for someone else says what you did with it.
// The payload of an encrypted frame is not shown. A TCP packet shows its flags, port and
// numbers; the packets of a flood, or of several pings, are one row, with how many there are.
import { useLayoutEffect, useRef } from "react";
import Mark from "./Mark.jsx";
import { Hexagon } from "./PixelIcons.jsx";

/** What a TCP packet says, over the last two columns so that its numbers fit on one line.
 *  @param {{frame: import("../types").Frame}} props */
function Segment({ frame: f }) {
  return (
    <td className="packet-payload" colSpan={2}>
      <span className="tcp-type">{f.type}</span>{" "}
      {f.flags} port {f.port}
      {f.count > 1 && <> <span className="chip tcp-count">x{f.count}</span></>}
      <span className="tcp-numbers">seq {f.seq}{f.ack !== null && ` ack ${f.ack}`}</span>
      {f.data && <span className="tcp-data">{f.data}</span>}
    </td>
  );
}

/** The class of a cell with a long address in it. @param {string} ip */
const fit = (ip) => (ip.length > 13 ? "is-long" : undefined);

/** @param {{frame: import("../types").Frame}} props */
function Row({ frame: f }) {
  return (
    <tr className={[f.broadcast && "is-broadcast", f.fate && "is-taken", f.encrypted && "is-encrypted"].filter(Boolean).join(" ")}>
      <td>{f.n}</td>
      {f.sources > 1 ? <td>{f.sources} sources</td> : <td className={fit(f.src)}>{f.src}</td>}
      <td className={f.broadcast ? undefined : fit(f.dst)}>{f.broadcast ? <span className="chip">broadcast</span> : f.dst}</td>
      {f.flags ? <Segment frame={f} /> : (
        <>
          <td>{f.type}</td>
          <td className="packet-payload">
            {f.encrypted ? <span className="packet-locked"><Mark name="lock" />encrypted</span> : f.payload}
            {f.count > 1 && <> <span className="chip tcp-count">x{f.count}</span></>}
            {f.fate && <> <span className={`packet-fate fate-${f.fate}`}>{f.fate}</span></>}
          </td>
        </>
      )}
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
