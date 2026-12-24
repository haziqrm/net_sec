// Settings (#/settings): motion and the worked example's starting speed (kept in
// this browser), replaying the introduction and resetting this session's progress, and
// a note that everything here is a simulation.
import { useState } from "react";
import ScreenFrame from "../components/ScreenFrame.jsx";
import { useLevels } from "../hooks/useLevels.js";
import { lastModule, navigate } from "../hooks/useRoute.js";
import {
  exampleSpeed, motionChoice, setExampleSpeed, setMotion, setTheme, systemReducesMotion, themeChoice,
} from "../prefs.js";
import { resetProgress } from "../progress.js";
import { requestTour } from "../tour/firstRun.js";

/**
 * One setting as a row of radio buttons.
 * @param {{id: string, label: string, value: string, options: [string, string][], onChange: (v: string) => void, note?: string, hidden?: boolean}} props
 */
function Choice({ id, label, value, options, onChange, note, hidden }) {
  return (
    <fieldset className="setting" hidden={hidden} aria-describedby={note ? `${id}-note` : undefined}>
      <legend className="setting-label">{label}</legend>
      <div className="setting-options">
        {options.map(([v, text]) => (
          <label key={v} className="option">
            <input type="radio" name={id} id={`${id}-${v}`} value={v} checked={value === v} onChange={() => onChange(v)} />
            <span>{text}</span>
          </label>
        ))}
      </div>
      {note && <p id={`${id}-note`} className="setting-note">{note}</p>}
    </fieldset>
  );
}

export default function Settings() {
  const [theme, setThemeState] = useState(themeChoice);
  const [motion, setMotionState] = useState(motionChoice);
  const [speed, setSpeedState] = useState(exampleSpeed);
  const [status, setStatus] = useState("");

  // The introduction plays on the first level of the module you were last in (or of the
  // first module that has one).
  const { modules } = useLevels();
  const open = (modules || []).filter((m) => m.status === "available");
  const mod = open.find((m) => m.id === lastModule()) || open[0];
  const first = mod && mod.levels.find((l) => l.status === "available");

  const motionNote = motion === "system"
    ? `Following your system's setting (${systemReducesMotion() ? "reduced" : "full"} motion).`
    : "Your choice here is used instead of your system's setting.";

  return (
    <ScreenFrame id="settings" windowTitle="Settings" title="Settings" back="#/">
      <div className="settings">
        {/* There is one dark theme for now: the choice still works but is not offered. */}
        <Choice id="set-theme" label="Theme" value={theme} hidden
          options={[["system", "System"], ["light", "Light"], ["dark", "Dark"]]}
          onChange={(v) => { setTheme(/** @type {any} */ (v)); setThemeState(v); }} />
        <Choice id="set-motion" label="Motion" value={motion} note={motionNote}
          options={[["system", "System"], ["reduce", "Reduced"], ["full", "Full"]]}
          onChange={(v) => { setMotion(/** @type {any} */ (v)); setMotionState(v); }} />
        <Choice id="set-speed" label="Worked example speed" value={speed}
          note={motion === "reduce" || (motion === "system" && systemReducesMotion())
            ? "With reduced motion the worked example always goes step by step." : undefined}
          options={[["slow", "Slow"], ["normal", "Normal"], ["step", "Step by step"]]}
          onChange={(v) => { setExampleSpeed(/** @type {any} */ (v)); setSpeedState(v); }} />
        <div className="setting-actions">
          <button id="replay-intro" type="button" disabled={!first}
            onClick={() => { requestTour(); navigate(`#/${mod.id}/${first.number}`); }}>
            Replay the introduction
          </button>
          <button id="reset-progress" type="button" onClick={() => { resetProgress(); setStatus("Progress reset: no levels are marked completed."); }}>
            Reset progress
          </button>
        </div>
        <p className="setting-status" role="status">{status}</p>
        <p className="setting-note">This is a simulation: nothing here touches a real network.</p>
      </div>
    </ScreenFrame>
  );
}
