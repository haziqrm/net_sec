// Level selection (#/<module>): "Level Selection" and one card per level, two on the
// first row and the third centred below. A card has the level's name, a one-line
// description and a square play button. A level completed in this session gets a green
// border and a drawn tick. Levels not built yet are dimmed with a "Coming soon" tooltip and show only
// "Level N": text not written yet is never shown.
import { useEffect } from "react";
import ScreenFrame from "../components/ScreenFrame.jsx";
import Soon from "../components/Soon.jsx";
import Mark from "../components/Mark.jsx";
import { PixelIcon } from "../components/PixelIcons.jsx";
import { useLevels } from "../hooks/useLevels.js";
import { redirect } from "../hooks/useRoute.js";
import { isCompleted } from "../progress.js";

/** @param {{module: string}} props */
export default function Levels({ module }) {
  const { modules, error } = useLevels();
  const mod = modules && modules.find((m) => m.id === module && m.status === "available");

  // An unknown module, or one with nothing to play: back to module selection.
  useEffect(() => {
    if (modules && !mod) redirect("#/modules");
  }, [modules, mod]);

  return (
    <ScreenFrame id="levels" windowTitle="Level select" back="#/modules"
      title={<><span className="title-display">Level</span>{" "}<span className="title-rest">Selection</span></>}>
      {error && <p className="screen-error" role="alert">{error}</p>}
      <ul className="level-grid" aria-label={mod ? `${mod.title} levels` : "Levels"}>
        {(mod ? mod.levels : []).map((l) => {
          const name = l.title ? `Level ${l.number}: ${l.title}` : `Level ${l.number}`;
          if (l.status !== "available") {
            return (
              <li key={l.id}>
                <Soon id={`level-${l.id}`} className="level-card" below>
                  <span className="level-name">{`Level ${l.number}`}</span>
                  <span className="play-button"><PixelIcon name="play" /></span>
                </Soon>
              </li>
            );
          }
          const done = isCompleted(l.id);
          return (
            <li key={l.id}>
              <div id={`level-${l.id}`} className={"level-card" + (done ? " is-done" : "")}>
                <span className="level-name">
                  {name}
                  {done && <><Mark name="tick" className="level-done" /><span className="sr-only"> (completed)</span></>}
                </span>
                {l.blurb && <span className="level-blurb">{l.blurb}</span>}
                <a id={`play-${l.id}`} href={`#/${module}/${l.number}`} className="play-button" aria-label={`Play ${name}`}>
                  <PixelIcon name="play" />
                </a>
              </div>
            </li>
          );
        })}
      </ul>
    </ScreenFrame>
  );
}
