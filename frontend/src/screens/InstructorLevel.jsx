// A level in Instructor Mode (#/instructor/<module>/<n>): the level screen, played in the
// lecturer's own game, with the lecturer's panel. It leaves nothing behind in the student's
// pages: no progress, no introduction, no hints used.
import { useRef, useState } from "react";
import InstructorBanner from "../components/InstructorBanner.jsx";
import InstructorPanel from "../components/InstructorPanel.jsx";
import { lecturerCalls, links } from "../instructor.js";
import LevelScreen from "./LevelScreen.jsx";

/** @param {{levelId: string, route: import("../hooks/useRoute.js").Route,
 *          guard: {current: ?((to: string) => boolean)}, arrived?: boolean}} props */
export default function InstructorLevel(props) {
  const [now, setNow] = useState(null); // the server's last answer
  const [open, setOpen] = useState(true);
  const [revealed, setRevealed] = useState(false);
  // What kind of defence each one is. A defence says so only while it is on, and a level opens
  // with all of its own on.
  const labels = useRef({});
  const [calls] = useState(() => lecturerCalls((answer) => {
    const { defence, more_defences: more = [] } = answer.response.snapshot.level;
    for (const d of [defence, ...more]) if (d) labels.current[d.name] = d.label;
    setNow(answer);
  }));
  const onReveal = async (on) => {
    const answer = await calls.reveal(on);
    setRevealed(on);
    return answer;
  };

  return (
    <LevelScreen
      {...props}
      calls={calls}
      links={links}
      banner={(
        <InstructorBanner>
          {now && now.about.edited && <span id="edited-badge" className="chip">Edited</span>}
          <a id="instructor-levels" href={links.list()}>All levels</a>
        </InstructorBanner>
      )}
      keys={(
        <button id="instructor-btn" type="button" className="key primary" aria-expanded={open} aria-controls="instructor-panel"
          onClick={() => setOpen((o) => !o)}>
          {open ? "Hide panel" : "Instructor"}
        </button>
      )}
      panel={(act) => open && now && (
        <InstructorPanel now={now} labels={labels.current} revealed={revealed} onReveal={onReveal} calls={calls} act={act} />
      )}
      progress={false}
      intros={false}
      coached={false}
    />
  );
}
