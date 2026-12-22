// Asks before something the student cannot undo or that gives the game away: showing
// the worked example, or restarting with the defence switched on or off.
// A native <dialog>: modal, keeps focus inside, and Esc cancels it.
import { useEffect, useRef } from "react";
import { Hexagon } from "./PixelIcons.jsx";

/**
 * @param {{id: string, open: boolean, title: string, text: string, confirmLabel: string,
 *          onConfirm: () => void, onClose: () => void}} props
 */
export default function ConfirmDialog({ id, open, title, text, confirmLabel, onConfirm, onClose }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog id={`${id}-dialog`} className="plate confirm" ref={ref} onClose={onClose} aria-labelledby={`${id}-title`}>
      <div className="panel-head"><Hexagon /><h2 id={`${id}-title`}>{title}</h2></div>
      <p>{text}</p>
      <div className="confirm-actions">
        <button id={`${id}-cancel`} type="button" onClick={onClose}>Cancel</button>
        <button id={`${id}-confirm`} type="button" className="confirm-go primary" onClick={onConfirm} autoFocus>
          {confirmLabel}
        </button>
      </div>
    </dialog>
  );
}
