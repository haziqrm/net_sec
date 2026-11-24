// The coach slot: one card between the terminal and its buttons, showing one thing at
// a time: a worked-example caption, an open hint, or else the feedback for the last
// command. When empty it is hidden and takes no space, so the
// terminal keeps its full height.
import { useRef } from "react";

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
 *
 * @typedef {FeedbackMessage | HintMessage | CaptionMessage} CoachMessage
 */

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
            <div className="coach-label">{label}</div>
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
                <div className="coach-text">{message.text}</div>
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
