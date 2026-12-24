// The briefing card: something new, such as a defence, explained once before the level.
// Only levels with a briefing have one, and it comes before the scenario card. A native
// <dialog>: modal, keeps focus inside, and Esc goes on, like the button.
import { useEffect, useRef } from "react";
import { Hexagon } from "./PixelIcons.jsx";

/** @param {{open: boolean, text: ?string, onContinue: () => void}} props */
export default function BriefingCard({ open, text, onContinue }) {
  const ref = useRef(null);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  // The first sentence names the subject: it stands out as a heading.
  const [, subject, rest] = /^(.+?\.)\s+(.*)$/s.exec(text || "") || [null, "", text || ""];
  return (
    <dialog id="briefing-card" className="plate confirm briefing-card" ref={ref} aria-labelledby="briefing-card-title"
      onCancel={(e) => { e.preventDefault(); onContinue(); }}>
      <div className="panel-head"><Hexagon /><h2 id="briefing-card-title">Briefing</h2></div>
      <p id="briefing-card-text">{subject && <strong>{subject}</strong>} {rest}</p>
      <div className="confirm-actions">
        <button id="briefing-card-go" type="button" className="primary" onClick={onContinue} autoFocus>Got it</button>
      </div>
    </dialog>
  );
}
