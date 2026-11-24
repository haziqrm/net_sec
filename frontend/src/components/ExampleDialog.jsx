// Asks before showing the worked example, since it gives away the whole solution.
// A native <dialog>: modal, traps focus, and Esc cancels it.
import { useEffect, useRef } from "react";

/** @param {{open: boolean, onConfirm: () => void, onClose: () => void}} props */
export default function ExampleDialog({ open, onConfirm, onClose }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog id="example-dialog" className="plate confirm" ref={ref} onClose={onClose} aria-labelledby="example-title">
      <h2 id="example-title">Show the worked example?</h2>
      <p>This shows the full solution. Your own game stays as it is.</p>
      <div className="confirm-actions">
        <button id="example-cancel" type="button" onClick={onClose}>Cancel</button>
        <button id="example-confirm" type="button" className="confirm-go" onClick={onConfirm} autoFocus>
          Show worked example
        </button>
      </div>
    </dialog>
  );
}
