// The frame of every screen outside a level: the Home icon top left (not on the main
// menu, which is home), Back top right
// (when there is somewhere to go back to) and the page heading, which takes focus when
// the screen opens so keyboard and screen-reader users start at the top.
import HomeLink from "./HomeLink.jsx";

/**
 * @param {{id: string, title: string, back?: string, children: any, wide?: boolean, home?: boolean}} props
 *   ``back`` is the address Back goes to; ``id`` names the screen for styling and checks
 */
export default function ScreenFrame({ id, title, back, children, wide = false, home = true }) {
  return (
    <div id={`screen-${id}`} className={"screen" + (wide ? " screen-wide" : "")}>
      <header className="screen-bar">
        {home ? <HomeLink /> : <span />}
        {back && <a id="back-link" href={back} className="back-link">Back</a>}
      </header>
      <main className="screen-body">
        <h1 id="page-title" className="screen-title" tabIndex={-1}>{title}</h1>
        {children}
      </main>
    </div>
  );
}
