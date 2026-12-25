// Queue panel, where other levels have their defence and monitor: a server's half-open
// connections, one slot for each it has room for. A slot in use shows who the server is
// waiting for and for how many ticks. A server with a blocklist also shows its limit and who
// it has blocked, the newest first. A server with SYN cookies keeps none, so
// it has no slots. Only a level that shows a server's queue has it.
import { whose } from "../format.js";

const CHIPS = 3; // there is room for these on the line

/** @param {{limit: number, blocked: string[]}} props */
function Blocklist({ limit, blocked }) {
  const more = blocked.length - CHIPS;
  return (
    <div className="queue-blocks">
      <p>Blocks an address after {limit} half-open connections</p>
      <h4>Blocked</h4>
      {blocked.length ? (
        <ul aria-live="polite">
          {blocked.slice(-CHIPS).reverse().map((ip) => <li key={ip} className="chip">{ip}</li>)}
          {more > 0 && <li>and {more} more</li>}
        </ul>
      ) : <span>none</span>}
    </div>
  );
}

/** @param {{servers: import("../types").TcpServer[]|undefined}} props */
export default function QueuePanel({ servers }) {
  if (!servers) return null;
  return servers.map((s) => {
    if (s.cookies) {
      return (
        <section key={s.name} id={`queue-${s.name}`} className="panel plate queue-panel has-cookies" aria-label={`${whose(s.name)} half-open connections`}>
          <p>The {s.name} keeps no half-open connections</p>
        </section>
      );
    }
    const used = s.half_open.length;
    const slots = Array.from({ length: s.queue_size }, (_, i) => s.half_open[i] || null);
    const id = `queue-${s.name}`;
    return (
      <section key={s.name} id={id} className={"panel plate queue-panel" + (used === s.queue_size ? " is-full" : "") + (s.limit !== undefined ? " has-blocklist" : "")}
        aria-label={`${whose(s.name)} half-open connections`}>
        <div className="queue-head">
          <h3>{whose(s.name)} half-open connections</h3>
          <p className="queue-used" aria-live="polite">{used} of {s.queue_size} used</p>
        </div>
        <ol className="queue-slots">
          {slots.map((e, i) => (
            <li key={i} className={e ? "is-used" : "is-free"}>
              {e ? <>{e.ip} <span>age {e.age}</span></> : "empty"}
            </li>
          ))}
        </ol>
        {s.limit !== undefined && <Blocklist limit={s.limit} blocked={s.blocked} />}
      </section>
    );
  });
}
