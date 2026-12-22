// Top bar: the Home icon and the breadcrumb "ARP › Level 1" on the left (the icon is
// the way home, so the breadcrumb does not repeat it); the goal, the replay button once
// the goal is met, Briefing, "?" (How this works: the interface tour, read-only) and FX
// (the screen effects) on the right. The theme switch is kept but hidden.
import { useState } from "react";
import { levelSubtitle } from "../format.js";
import { fxOn, setFx } from "../prefs.js";
import HomeLink from "./HomeLink.jsx";
import Mark from "./Mark.jsx";

export default function TopBar({ route, level, goal, briefingOpen, onBriefing, replaying, onReplay, theme, onTheme, onHelp, helpDisabled }) {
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
            <a href={`#/${module}`} className="crumb-link" id="crumb-module">{module.toUpperCase()}</a>
            <span className="crumb-sep" aria-hidden="true"> › </span>
            <span id="crumb" aria-current="page">Level {n}</span>{" "}
            <span id="level-sub" className="level-sub">{level ? levelSubtitle(level) : ""}</span>
          </h1>
        </nav>
      </div>
      <div className="topbar-right">
        <p id="goal-line" className={"goal-line" + (goal && goal.met ? " met" : "")} aria-live="polite">
          {goal && goal.met && <Mark name="tick" className="goal-mark" />}
          {!goal ? "Goal: …" : goal.met ? `Goal reached: ${goal.text}` : `Goal: ${goal.text}`}
        </p>
        <button
          id="replay-btn"
          type="button"
          className="replay-btn primary"
          hidden={!(goal && goal.met)}
          disabled={replaying}
          onClick={onReplay}
        >
          Replay with static ARP entry
        </button>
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
        <span className="tip-wrap">
          <button id="help-btn" type="button" className="help-btn" aria-label="How this works"
            disabled={helpDisabled} onClick={onHelp}>
            <span aria-hidden="true">?</span>
          </button>
          <span className="tip-bubble" aria-hidden="true">How this works</span>
        </span>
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
