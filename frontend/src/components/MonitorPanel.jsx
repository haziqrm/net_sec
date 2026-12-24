// Monitor panel, joined to the bottom of the defence panel: the address pairs the
// network's monitor has on record and the alarms it has raised, newest last. One line each,
// so the map keeps its room. MACs are shortened as on the map; the terminal has them in
// full. Only a level with a monitor has it.
import { shortMacs } from "../format.js";

/** @param {{monitor: ?import("../types").Monitor}} props */
export default function MonitorPanel({ monitor }) {
  if (!monitor) return null;
  const { records, alarms } = monitor;
  return (
    <section id="monitor-panel" className="panel plate monitor-panel" aria-label="Address monitor">
      <div className="monitor-line">
        <h3 id="monitor-records-title">Records</h3>
        <ul id="monitor-records" aria-labelledby="monitor-records-title">
          {records.map((r, i) => <li key={i}>{r.ip} <span>{shortMacs(r.mac)}</span></li>)}
        </ul>
      </div>
      <div className={"monitor-line" + (alarms.length ? " is-alarmed" : "")}>
        <h3 id="monitor-alarms-title">Alarms</h3>
        <ol id="monitor-alarms" aria-labelledby="monitor-alarms-title" aria-live="polite">
          {alarms.map((a) => <li key={a.n}>{a.ip} was {shortMacs(a.old_mac)}, now {shortMacs(a.new_mac)}</li>)}
          {!alarms.length && <li>none</li>}
        </ol>
      </div>
    </section>
  );
}
