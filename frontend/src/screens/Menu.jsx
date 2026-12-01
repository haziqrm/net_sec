// The main menu (#/): the title and three buttons, Play, Instructor Mode (not built
// yet, so dimmed with a "Coming soon" tooltip) and Settings. Nothing else.
import ScreenFrame from "../components/ScreenFrame.jsx";
import Soon from "../components/Soon.jsx";

export default function Menu() {
  return (
    <ScreenFrame id="menu" home={false} title={(
      <><span className="title-line">Network Security</span>{" "}<span className="title-line">Playground</span></>
    )}>
      <nav className="menu-actions" aria-label="Main menu">
        <a id="menu-play" href="#/modules" className="menu-button">Play</a>
        <Soon id="menu-instructor" className="menu-button">Instructor Mode</Soon>
        <a id="menu-settings" href="#/settings" className="menu-button">Settings</a>
      </nav>
    </ScreenFrame>
  );
}
