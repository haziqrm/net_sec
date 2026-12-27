// The frame of every screen outside a level: a window with a title bar, the Home icon top
// left (not on the main menu, which is home), Back top right (when there is somewhere to
// go back to) and the page heading, which takes focus when the screen opens so keyboard
// and screen-reader users start at the top.
import HomeLink from "./HomeLink.jsx";
import { Hexagon } from "./PixelIcons.jsx";

/**
 * @param {{id: string, windowTitle: string, title: any, back?: string, children: any, home?: boolean, note?: any}} props
 *   ``back`` is the address Back goes to; ``id`` names the screen for styling and checks;
 *   ``windowTitle`` is the title bar's text (decoration: the heading names the screen);
 *   ``note`` stands between Home and Back
 */
export default function ScreenFrame({ id, windowTitle, title, back, children, home = true, note }) {
  return (
    <div id={`screen-${id}`} className="screen">
      <div className="window-bar" aria-hidden="true"><Hexagon /><span>{windowTitle}</span></div>
      <header className="screen-bar">
        {home ? <HomeLink /> : <span />}
        {note}
        {back && <a id="back-link" href={back} className="back-link">Back</a>}
      </header>
      <main className="screen-body">
        <h1 id="page-title" className="screen-title" tabIndex={-1}>{title}</h1>
        {children}
      </main>
    </div>
  );
}
