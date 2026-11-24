// The coach slot: one card between the terminal and its buttons, showing one thing at
// a time: an open hint, or else the feedback for the last command. Worked-example
// captions will use the same slot. When empty it is hidden and takes no space, so the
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
 * @typedef {FeedbackMessage | HintMessage} CoachMessage
 */

/** Text with `backticked` parts as <code>. Rendered as text, never as HTML. */
function WithCode({ text }) {
  return text.split(/`([^`]+)`/).map((part, i) => (i % 2 ? <code key={i}>{part}</code> : part));
}

/** @param {{message: ?CoachMessage, onDismiss: () => void, onNextHint: () => void}} props */
export default function Coach({ message, onDismiss, onNextHint }) {
  const closeRef = useRef(null);
  const isHint = message && message.kind === "hint";
  const cls = !message ? "" : isHint ? " coach-hint" : ` coach-${message.level}`;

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
            <div className="coach-label">
              {isHint ? `Hint ${message.hint} of ${message.total}` : "Last command"}
            </div>
            {isHint ? (
              <>
                <div className="coach-text"><WithCode text={message.text} /></div>
                {message.hint < message.total ? (
                  <button id="next-hint-btn" type="button" className="key coach-next" onClick={next}>Next hint</button>
                ) : (
                  <div className="coach-detail">That was the last hint for this step.</div>
                )}
              </>
            ) : (
              <>
                <div className="coach-text">{message.text}</div>
                {message.detail && <div className="coach-detail">{message.detail}</div>}
              </>
            )}
          </div>
          <button type="button" className="coach-close" aria-label="Dismiss" ref={closeRef} onClick={onDismiss}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </>
      )}
    </div>
  );
}
