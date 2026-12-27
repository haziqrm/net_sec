// Holds the map at the height it has when the level opens, whatever panels come and go under
// it. A student's level never changes its panels, so this is only for Instructor Mode. The
// height is kept in rem, so the map still grows and shrinks with the window.
// @ts-check
import { useEffect, useState } from "react";

// A level with these panels has larger map text, because its map is smaller (level.css).
const SMALL = ":has(~ .has-blocklist), :has(~ .link-panel)";

/**
 * @param {boolean} on     whether to hold it
 * @param {boolean} ready  whether the level is on the screen
 * @returns {{className: string, style?: import("react").CSSProperties}} for the map's column
 */
export function useSteadyMap(on, ready) {
  const [map, setMap] = useState(/** @type {?{height: number, small: boolean}} */ (null));
  useEffect(() => {
    if (!on || !ready || map) return undefined;
    let live = true;
    document.fonts.ready.then(() => { // the panels have their real height once the font is there
      const panel = document.querySelector(".map-panel");
      if (!live || !panel) return;
      const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
      setMap({ height: panel.getBoundingClientRect().height / rem, small: panel.matches(SMALL) });
    });
    return () => { live = false; };
  }, [on, ready, map]);
  if (!on) return { className: "stage-left" };
  return {
    className: `stage-left is-steady${map ? " is-held" : ""}${map && map.small ? " is-small" : ""}`,
    style: map ? /** @type {any} */ ({ "--map-height": `${map.height}rem` }) : undefined,
  };
}
