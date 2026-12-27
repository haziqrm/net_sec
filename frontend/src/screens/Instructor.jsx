// Instructor Mode's level selection (#/instructor): a card for every level that is built,
// grouped by module, with its tier. It shows no progress: that is the student's.
import InstructorBanner from "../components/InstructorBanner.jsx";
import ScreenFrame from "../components/ScreenFrame.jsx";
import { useLevels } from "../hooks/useLevels.js";
import { LEVELS, links } from "../instructor.js";
import { LevelCard, TIER_NAME } from "./Levels.jsx";

export default function Instructor() {
  const { modules, error } = useLevels(LEVELS);
  return (
    <ScreenFrame id="instructor" windowTitle="Instructor mode" back="#/" note={<InstructorBanner />}
      title={<><span className="title-display">Instructor</span>{" "}<span className="title-rest">Mode</span></>}>
      {error && <p className="screen-error" role="alert">{error}</p>}
      {(modules || []).map((m) => (
        <section key={m.id} aria-labelledby={`instructor-${m.id}`}>
          <h2 id={`instructor-${m.id}`} className="tier-title">{m.title}</h2>
          <ul className="level-grid is-many">
            {m.levels.map((l) => (
              <LevelCard key={l.id} level={l} href={links.level(m.id, l.number)} tick={false} badge={TIER_NAME[l.tier] || l.tier} />
            ))}
          </ul>
        </section>
      ))}
    </ScreenFrame>
  );
}
