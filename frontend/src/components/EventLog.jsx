// Event log: oldest first, one line per entry. Lines with details (the
// "why" and the checks) expand. The scroll position snaps to the top of a whole line,
// so the first visible line is never cut in half.
import { useLayoutEffect, useRef } from "react";
import WithCode from "./Code.jsx";
import Mark from "./Mark.jsx";
import { Hexagon } from "./PixelIcons.jsx";

/**
 * @typedef {Object} LogEntry
 * @property {number} id
 * @property {string} time          T+mm:ss
 * @property {string} level         success | info | warn | error | event | summary
 * @property {string} [cls]         extra class, e.g. "replay"
 * @property {string} [tag]         event kind
 * @property {string} [cmd]         the command line
 * @property {string} text
 * @property {{hint?: string, why?: string, trace?: import("../types").TraceStep[], note?: string}} [details]
 * @property {boolean} [open]       start expanded
 */

function snapToEnd(log) {
  log.style.paddingBottom = "0px";
  const max = log.scrollHeight - log.clientHeight;
  if (max <= 0) return;
  const first = [...log.children].find((li) => li.offsetTop >= max);
  const top = first ? first.offsetTop : max;
  log.style.paddingBottom = `${top - max}px`;
  log.scrollTop = top;
}

function Trace({ trace }) {
  return (
    <ol className="trace">
      {trace.map((step, i) => {
        let value = step.result;
        let cls;
        if (value === true) { value = "yes"; cls = "yes"; }
        else if (value === false) { value = "no"; cls = "no"; }
        return (
          <li key={i}>
            {step.check + ": "}
            <span className={cls}>{String(value)}</span>
          </li>
        );
      })}
    </ol>
  );
}

function Details({ d }) {
  return (
    <div className="log-details">
      {d.hint && <div className="log-hint"><WithCode text={d.hint} /></div>}
      {d.why && <div className="ev-why">{d.why}</div>}
      {d.trace && d.trace.length > 0 && <Trace trace={d.trace} />}
      {d.note && <div>{d.note}</div>}
    </div>
  );
}

const hasDetails = (d) => !!d && !!(d.hint || d.why || d.note || (d.trace && d.trace.length));

/** @param {{entry: LogEntry}} props */
function Line({ entry }) {
  const withDetails = hasDetails(entry.details);
  const Tag = withDetails ? "summary" : "div";
  const line = (
    <Tag className="log-line">
      {/* A drawn chevron that turns when the details open (not a ▸ glyph). */}
      {withDetails && <Mark name="chevron" className="log-chevron" />}
      <span className="log-time">{entry.time}</span>
      {entry.tag && <span className="ev-kind">{entry.tag}</span>}
      {entry.cmd && <span className="log-cmd">{entry.cmd}</span>}
      <span className="log-text"><WithCode text={entry.text} /></span>
    </Tag>
  );
  return (
    <li className={[entry.level, entry.cls].filter(Boolean).join(" ")}>
      {withDetails ? (
        <details open={entry.open || undefined}>
          {line}
          <Details d={entry.details} />
        </details>
      ) : (
        line
      )}
    </li>
  );
}

/** @param {{entries: LogEntry[]}} props */
export default function EventLog({ entries }) {
  const ref = useRef(null);
  useLayoutEffect(() => {
    if (ref.current) snapToEnd(ref.current);
  }, [entries]);
  return (
    <section className="panel plate log-panel" aria-label="Event log">
      <div className="panel-head">
        <Hexagon />
        <h2>Event log</h2>
      </div>
      <ol id="log" className="log" ref={ref}>
        {entries.map((e) => (
          <Line key={e.id} entry={e} />
        ))}
      </ol>
    </section>
  );
}
