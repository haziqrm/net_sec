// Top bar: the Home icon and the breadcrumb "ARP › Level 1" on the left (the icon is
// the way home, so the breadcrumb does not repeat it); the goal step to do now with a
// mark for each step (and, once the level is won, its summary), Briefing, "?" (How this works: the interface tour, read-only) and FX
// (the screen effects) on the right. A ``banner`` goes above them. The theme switch is kept but hidden.
import { useState } from "react";
import { levelSubtitle } from "../format.js";
import { fxOn, setFx } from "../prefs.js";
import HomeLink from "./HomeLink.jsx";
import Mark from "./Mark.jsx";

/** Where a student's level selection and levels are. */
export const studentLinks = {
  /** @param {string} module */
  list: (module) => `#/${module}`,
  /** @param {string} module @param {number} n */
  level: (module, n) => `#/${module}/${n}`,
};

export default function TopBar({ route, level, goal, onSummary, briefingOpen, onBriefing, theme, onTheme, onHelp, helpDisabled, links = studentLinks, banner }) {
  const module = route && route.module ? route.module : "arp";
  const n = route && route.n ? route.n : 1;
  const target = theme === "light" ? "dark" : "light";
  const [fx, setFxState] = useState(fxOn);
  const themeName = `Switch to ${target} mode`;
  return (
    <header className="topbar plate">
      <div className="crumb">
        <HomeLink />
        <nav aria-label="Breadcrumb" className="breadcrumb">
          <h1 id="page-title" tabIndex={-1}>
            <a href={links.list(module)} className="crumb-link" id="crumb-module">{module.toUpperCase()}</a>
            <span className="crumb-sep" aria-hidden="true"> › </span>
            <span id="crumb" aria-current="page">Level {n}</span>{" "}
            <span id="level-sub" className="level-sub">{level ? levelSubtitle(level) : ""}</span>
          </h1>
        </nav>
      </div>
      <div className={"topbar-right" + (banner ? " has-banner" : "")}>
        {banner}
        <div id="goal-line" className={"goal-line" + (goal && goal.met ? " met" : "")}>
          <p id="goal-now" aria-live="polite">
            {!goal ? "Goal: …" : goal.met ? "Goal reached" : `Goal: ${goal.steps.find((s) => !s.met)?.text || goal.text}`}
          </p>
          {goal && (
            <ol id="goal-ticks" className="goal-ticks" aria-label="Goal steps">
              {goal.steps.map((s, i) => (
                <li key={i} className={s.met ? "met" : ""} title={s.text}>
                  <Mark name={s.met ? "tick" : "open"} className="goal-mark" />
                  <span aria-hidden="true">Step {i + 1}</span>
                  <span className="sr-only">{s.text}: {s.met ? "done" : "to do"}</span>
                </li>
              ))}
            </ol>
          )}
        </div>
        {onSummary && (
          <button id="summary-btn" type="button" className="summary-btn primary" onClick={onSummary}>Summary</button>
        )}
        <button
          id="briefing-btn"
          type="button"
          className="briefing-btn"
          aria-expanded={briefingOpen ? "true" : "false"}
          aria-controls="briefing-drawer"
          onClick={onBriefing}
        >
          Briefing
        </button>
        {onHelp && (
          <span className="tip-wrap">
            <button id="help-btn" type="button" className="help-btn" aria-label="How this works"
              disabled={helpDisabled} onClick={onHelp}>
              <span aria-hidden="true">?</span>
            </button>
            <span className="tip-bubble" aria-hidden="true">How this works</span>
          </span>
        )}
        {/* There is one dark theme for now: the switch still works but is not shown. */}
        <button id="theme-btn" type="button" className="theme-toggle" hidden aria-label={themeName} title={themeName} onClick={onTheme}>
          <svg className="icon-moon" viewBox="0 0 24 24" aria-hidden="true">
            <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5z" />
          </svg>
          <svg className="icon-sun" viewBox="0 0 24 24" aria-hidden="true">
            <circle cx="12" cy="12" r="4" />
            <path d="M12 2v2M12 20v2M4.9 4.9l1.4 1.4M17.7 17.7l1.4 1.4M2 12h2M20 12h2M4.9 19.1l1.4-1.4M17.7 6.3l1.4-1.4" />
          </svg>
          <span id="theme-label" aria-hidden="true">{target === "light" ? "Light mode" : "Dark mode"}</span>
        </button>
        <button id="fx-btn" type="button" className="fx-btn" aria-pressed={fx} aria-label="Screen effects" title="Screen effects"
          onClick={() => { setFx(!fx); setFxState(!fx); }}>
          FX
        </button>
      </div>
    </header>
  );
}
