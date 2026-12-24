// The card at the end of a level: what the attack was, the defence and its weakness, what
// it costs and what it is in practice, then the question that leads to the next level.
// Opens once the level is won, and again from the Summary button. Every row is shown, also
// when it is "none". A native <dialog>: modal, keeps focus inside, and Esc closes it.
import { useEffect, useRef } from "react";
import WithCode from "./Code.jsx";
import { Hexagon } from "./PixelIcons.jsx";

/**
 * @param {{open: boolean, title: string, summary: import("../types").Snapshot["summary"],
 *          onContinue: () => void, onClose: () => void}} props
 */
export default function SummaryCard({ open, title, summary, onContinue, onClose }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) {
      dialog.showModal();
      dialog.querySelector("#summary-continue")?.focus(); // showModal would pick the first
    }
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog id="summary-card" className="plate confirm summary-card" ref={ref} aria-labelledby="summary-title" onClose={onClose}>
      <div className="panel-head"><Hexagon /><h2 id="summary-title">{title}</h2></div>
      {summary && (
        <>
          <p className="summary-done">Level complete</p>
          <dl id="summary-rows" className="summary-rows">
            {summary.rows.map((row) => (
              <div key={row.label}><dt>{row.label}</dt><dd><WithCode text={row.text} /></dd></div>
            ))}
          </dl>
          {summary.next && <p id="summary-next" className="summary-next"><span>Next:</span> {summary.next}</p>}
        </>
      )}
      <div className="confirm-actions">
        <button id="summary-close" type="button" onClick={onClose}>Stay here</button>
        <button id="summary-continue" type="button" className="primary" onClick={onContinue}>Continue</button>
      </div>
    </dialog>
  );
}
