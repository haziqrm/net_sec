// The coach slot: one card between the terminal and its buttons, showing one thing at
// a time: a worked-example caption, an open hint, or else the feedback for the last
// command. When empty it is hidden and takes no space, so the
// terminal keeps its full height.
import { useRef } from "react";
import { shortMacs } from "../format.js";

/**
 * @typedef {Object} FeedbackMessage
 * @property {"feedback"} kind
 * @property {"success"|"info"|"warn"|"error"} level
 * @property {string} text
 * @property {?string} [detail]
 *
 * @typedef {Object} HintMessage
 * @property {"hint"} kind
 * @property {number} step       goal step, from 0
 * @property {number} hint       hint level shown, from 1
 * @property {number} total      hints for this step
 * @property {string} text       `code` in backticks
 *
 * @typedef {Object} CaptionMessage
 * @property {"caption"} kind
 * @property {number} step       worked-example step, from 1 (0 before the first)
 * @property {number} total
 * @property {string} text
 * @property {string} [detail]   what the step showed, once it has run
 * @property {{part: string, meaning: string}[]} [notes]  parts of the typed command
 * @property {{host: string, ip: string, from: ?string, to: ?string}} [change]  an ARP entry it changed
 *
 * @typedef {FeedbackMessage | HintMessage | CaptionMessage} CoachMessage
 */

// Small drawn marks for the label: a tick, a warning triangle, a cross, an "i", a
// light bulb (hint) and a play mark (worked example).
const ICON = {
  success: "M5 12.5l4.5 4.5L19 7.5",
  warn: "M12 4l9 16H3z M12 10v4 M12 17.5v.01",
  error: "M6 6l12 12M18 6L6 18",
  info: "M12 3a9 9 0 1 0 0 18a9 9 0 1 0 0-18z M12 11v6 M12 7.5v.01",
  hint: "M9 18h6 M10 21h4 M12 3a6 6 0 0 0-3.5 10.9c.6.5 1 1.2 1 2.1h5c0-.9.4-1.6 1-2.1A6 6 0 0 0 12 3z",
  caption: "M7 4l12 8-12 8z",
};

function KindIcon({ name }) {
  return (
    <svg className="coach-icon" viewBox="0 0 24 24" aria-hidden="true"><path d={ICON[name] || ICON.info} /></svg>
  );
}

/** An ARP entry before and after a step, e.g. 10.0.0.1 → ..:01 becomes 10.0.0.1 → ..:09. */
function ArpChange({ change }) {
  const entry = (mac) => `${change.ip} → ${mac ? shortMacs(mac) : "(none)"}`;
  return (
    <div id="coach-change" className="coach-change">
      <div className="coach-change-head">{`${change.host}'s ARP table`}</div>
      <div><span className="coach-change-when">before</span><code>{entry(change.from)}</code></div>
      <div><span className="coach-change-when">after</span><code className="coach-change-new">{entry(change.to)}</code></div>
    </div>
  );
}

/** Text with `backticked` parts as <code>. Rendered as text, never as HTML. */
function WithCode({ text }) {
  return text.split(/`([^`]+)`/).map((part, i) => (i % 2 ? <code key={i}>{part}</code> : part));
}

/** @param {{message: ?CoachMessage, onDismiss: () => void, onNextHint: () => void, onExample: () => void}} props */
export default function Coach({ message, onDismiss, onNextHint, onExample }) {
  const closeRef = useRef(null);
  const kind = message && message.kind;
  const isHint = kind === "hint";
  const cls = !message ? "" : kind === "feedback" ? ` coach-${message.level}` : ` coach-${kind}`;
  const label = !message ? ""
    : isHint ? `Hint ${message.hint} of ${message.total}`
    : kind === "caption" ? (message.step ? `Worked example · step ${message.step} of ${message.total}` : "Worked example")
    : "Last command";

  const next = () => {
    // The Next button goes away on the last hint; keep focus inside the card.
    if (message.hint + 1 >= message.total) closeRef.current?.focus();
    onNextHint();
  };

  return (
    <div id="coach" className={"coach" + cls} role="status" hidden={!message}>
      {message && (
        <>
          <div className="coach-body">
            <div className="coach-label"><KindIcon name={kind === "feedback" ? message.level : kind} />{label}</div>
            {isHint ? (
              <>
                <div className="coach-text"><WithCode text={message.text} /></div>
                {message.hint < message.total ? (
                  <button id="next-hint-btn" type="button" className="key coach-next" onClick={next}>Next hint</button>
                ) : (
                  <div className="coach-offer">
                    <span className="coach-detail">Last hint. Still stuck?</span>
                    <button id="hint-example-btn" type="button" className="key coach-next" onClick={onExample}>
                      Worked example
                    </button>
                  </div>
                )}
              </>
            ) : (
              <>
                {message.text && <div className="coach-text">{message.text}</div>}
                {message.notes && message.notes.length > 0 && (
                  <dl id="coach-notes" className="coach-notes">
                    {message.notes.map((n) => (
                      <div key={n.part}><dt><code>{n.part}</code></dt><dd>{n.meaning}</dd></div>
                    ))}
                  </dl>
                )}
                {message.change && <ArpChange change={message.change} />}
                {message.detail && <div className="coach-detail">{message.detail}</div>}
              </>
            )}
          </div>
          {kind !== "caption" && (
            <button type="button" className="coach-close" aria-label="Dismiss" ref={closeRef} onClick={onDismiss}>
              <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
            </button>
          )}
        </>
      )}
    </div>
  );
}
