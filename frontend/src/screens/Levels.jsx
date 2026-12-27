// Level selection (#/<module>): "Level Selection" and one card per level. Up to three
// levels are two on the first row and the third centred below; more are smaller, three to
// a row. Levels are grouped by tier, with a heading each once there is more than one. A card has the level's name, a one-line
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

/** Tier headings, in order. */
export const TIER_NAME = { course: "Course", beyond: "Beyond the course" };

/**
 * @param {{level: import("../hooks/useLevels.js").LevelInfo, href: string, tick?: boolean, badge?: string}} props
 *   ``href`` is where the play button leads; ``tick`` marks a level completed in this
 *   session; ``badge`` is a word about the level
 */
export function LevelCard({ level: l, href, tick = true, badge }) {
  if (l.status !== "available") {
    return (
      <li>
        <Soon id={`level-${l.id}`} className="level-card" below>
          <span className="level-name">{`Level ${l.number}`}</span>
          <span className="play-button"><PixelIcon name="play" /></span>
        </Soon>
      </li>
    );
  }
  const name = l.title ? `Level ${l.number}: ${l.title}` : `Level ${l.number}`;
  const done = tick && isCompleted(l.id);
  return (
    <li>
      <div id={`level-${l.id}`} className={"level-card" + (done ? " is-done" : "")}>
        {badge && <span className="chip level-badge">{badge}</span>}
        <span className="level-name">
          {name}
          {done && <><Mark name="tick" className="level-done" /><span className="sr-only"> (completed)</span></>}
        </span>
        {l.blurb && <span className="level-blurb">{l.blurb}</span>}
        <a id={`play-${l.id}`} href={href} className="play-button" aria-label={`Play ${name}`}>
          <PixelIcon name="play" />
        </a>
      </div>
    </li>
  );
}

/** @param {{module: string}} props */
export default function Levels({ module }) {
  const { modules, error } = useLevels();
  const mod = modules && modules.find((m) => m.id === module && m.status === "available");

  // An unknown module, or one with nothing to play: back to module selection.
  useEffect(() => {
    if (modules && !mod) redirect("#/modules");
  }, [modules, mod]);

  const all = mod ? mod.levels : [];
  const tiers = [...new Set([...Object.keys(TIER_NAME), ...all.map((l) => l.tier)])];
  const groups = tiers.map((t) => /** @type {const} */ ([t, all.filter((l) => l.tier === t)])).filter(([, ls]) => ls.length);

  return (
    <ScreenFrame id="levels" windowTitle="Level select" back="#/modules"
      title={<><span className="title-display">Level</span>{" "}<span className="title-rest">Selection</span></>}>
      {error && <p className="screen-error" role="alert">{error}</p>}
      {groups.map(([tier, levels]) => (
        <section key={tier} className="level-tier" aria-labelledby={groups.length > 1 ? `tier-${tier}` : undefined}>
          {groups.length > 1 && <h2 id={`tier-${tier}`} className="tier-title">{TIER_NAME[tier] || tier}</h2>}
          <ul className={"level-grid" + (all.length > 3 ? " is-many" : "")}
            aria-label={groups.length > 1 ? undefined : mod ? `${mod.title} levels` : "Levels"}>
            {levels.map((l) => <LevelCard key={l.id} level={l} href={`#/${module}/${l.number}`} />)}
          </ul>
        </section>
      ))}
    </ScreenFrame>
  );
}
