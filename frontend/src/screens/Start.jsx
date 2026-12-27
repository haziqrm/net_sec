// The start screen, before the main menu: asks for the study's participant code, or lets
// you practise without one. Shown once per browser tab, whatever address was opened; that
// address follows once the question is answered.
import { useState } from "react";
import { joinStudy } from "../api.js";
import ScreenFrame from "../components/ScreenFrame.jsx";
import { CODE, isStudentNumber, setParticipant } from "../participant.js";

const RULE = "A code is 4 to 10 letters and digits.";
const STUDENT_NUMBER = "That looks like a student number. Please use the code you were given.";

/** @param {{onDone: () => void}} props */
export default function Start({ onDone }) {
  const [code, setCode] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    if (busy) return;
    if (isStudentNumber(code) || !CODE.test(code)) {
      setError(isStudentNumber(code) ? STUDENT_NUMBER : RULE);
      document.getElementById("participant-code")?.focus();
      return;
    }
    setBusy(true);
    try {
      await joinStudy(code);
    } catch (err) {
      setError(err.message);
      setBusy(false);
      return;
    }
    setParticipant(code);
    onDone();
  };

  return (
    <ScreenFrame id="start" windowTitle="Start" home={false}
      title={<><span className="title-display">Participant</span>{" "}<span className="title-rest">code</span></>}>
      <form id="start-form" className="start-form" noValidate autoComplete="off" onSubmit={submit}>
        <label htmlFor="participant-code">Enter the code you were given:</label>
        <input id="participant-code" type="text" maxLength={10} spellCheck={false} autoCapitalize="characters" autoFocus
          value={code} aria-invalid={!!error} aria-describedby="start-error start-note"
          onChange={(e) => { setCode(e.target.value.toUpperCase()); setError(""); }} />
        <p id="start-error" className="start-error" role="alert">{error}</p>
        <div className="setting-actions">
          <button id="start-code" type="submit" className="primary" disabled={busy}>Continue</button>
          <button id="start-practice" type="button" disabled={busy} onClick={() => { setParticipant(""); onDone(); }}>
            Practice without a code
          </button>
        </div>
        <p id="start-note" className="start-note">
          With a code, the commands you type, the hints you open and your progress are recorded under that code.
          Practice is not recorded.
        </p>
      </form>
    </ScreenFrame>
  );
}
