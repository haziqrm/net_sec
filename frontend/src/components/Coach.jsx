// The coach slot: one card between the terminal and its buttons, showing one thing at
// a time. For now that is the feedback for the last command; hints and worked-example
// captions will use the same slot. When empty it is hidden and takes no space, so the
// terminal keeps its full height.

/**
 * @typedef {Object} CoachMessage
 * @property {"feedback"} kind
 * @property {"success"|"info"|"warn"|"error"} level
 * @property {string} text
 * @property {?string} [detail]
 */

const LABEL = { feedback: "Last command" };

/** @param {{message: ?CoachMessage, onDismiss: () => void}} props */
export default function Coach({ message, onDismiss }) {
  return (
    <div id="coach" className={"coach" + (message ? ` coach-${message.level}` : "")} role="status" hidden={!message}>
      {message && (
        <>
          <div className="coach-body">
            <div className="coach-label">{LABEL[message.kind]}</div>
            <div className="coach-text">{message.text}</div>
            {message.detail && <div className="coach-detail">{message.detail}</div>}
          </div>
          <button type="button" className="coach-close" aria-label="Dismiss" onClick={onDismiss}>
            <svg viewBox="0 0 24 24" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18" /></svg>
          </button>
        </>
      )}
    </div>
  );
}
