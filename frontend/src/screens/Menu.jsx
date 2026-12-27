// The main menu (#/): the logo and the choices, Play and Settings, with Instructor Mode
// between them only if the server offers it. Nothing else.
import ScreenFrame from "../components/ScreenFrame.jsx";
import { useLevels } from "../hooks/useLevels.js";

export default function Menu() {
  const { instructor } = useLevels();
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
        {instructor && <a id="menu-instructor" href="#/instructor" className="menu-button">Instructor Mode</a>}
        <a id="menu-settings" href="#/settings" className="menu-button">Settings</a>
      </nav>
    </ScreenFrame>
  );
}
