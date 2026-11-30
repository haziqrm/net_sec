// The main menu (#/): the title, a small network scene, and Play, Instructor Mode
// (not built yet, so shown as "Coming soon") and Settings.
import ScreenFrame from "../components/ScreenFrame.jsx";
import NetworkScene from "../components/NetworkScene.jsx";

export default function Menu() {
  return (
    <ScreenFrame id="menu" wide home={false} title={(
      <span className="lockup"><span className="lockup-top">Network Security</span>{" "}
        <span className="lockup-bottom">Playground</span></span>
    )}>
      <p className="menu-lede">Play the attacker on a simulated network, then see the defence stop you.</p>
      <NetworkScene />
      <nav className="menu-actions" aria-label="Main menu">
        <a id="menu-play" href="#/modules" className="menu-button primary">Play</a>
        <span id="menu-instructor" className="menu-button menu-soon" role="link" aria-disabled="true" tabIndex={0}>
          Instructor Mode <span className="soon">Coming soon</span>
        </span>
        <a id="menu-settings" href="#/settings" className="menu-button">Settings</a>
      </nav>
      <p className="menu-note">A simulation: nothing here touches a real network.</p>
    </ScreenFrame>
  );
}
