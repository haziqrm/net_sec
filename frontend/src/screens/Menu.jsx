// The main menu (#/): the logo and three choices, Play, Instructor Mode (not built
// yet, so dimmed with a "Coming soon" tooltip) and Settings. Nothing else.
import ScreenFrame from "../components/ScreenFrame.jsx";
import Soon from "../components/Soon.jsx";

export default function Menu() {
  return (
    <ScreenFrame id="menu" windowTitle="Main menu" home={false} title={(
      <>
        <span className="title-name">Network Security Playground</span>
        {/* The logo is a picture made of letters: a working title, used only here. */}
        <span className="logo" aria-hidden="true">
          <span className="logo-green" data-text="Packet" /><span className="logo-white" data-text="HEIST" />
        </span>
      </>
    )}>
      <nav className="menu-actions" aria-label="Main menu">
        <a id="menu-play" href="#/modules" className="menu-button">Play</a>
        <Soon id="menu-instructor" className="menu-button">Instructor Mode</Soon>
        <a id="menu-settings" href="#/settings" className="menu-button">Settings</a>
      </nav>
    </ScreenFrame>
  );
}
