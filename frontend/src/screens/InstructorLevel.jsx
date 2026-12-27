// A level in Instructor Mode (#/instructor/<module>/<n>): the level screen, played in the
// lecturer's own game. It leaves nothing behind in the student's pages: no progress, no
// introduction, no hints used.
import { useState } from "react";
import InstructorBanner from "../components/InstructorBanner.jsx";
import { lecturerCalls, links } from "../instructor.js";
import LevelScreen from "./LevelScreen.jsx";

/** @param {{levelId: string, route: import("../hooks/useRoute.js").Route,
 *          guard: {current: ?((to: string) => boolean)}, arrived?: boolean}} props */
export default function InstructorLevel(props) {
  const [calls] = useState(lecturerCalls);
  const banner = <InstructorBanner><a id="instructor-levels" href={links.list()}>All levels</a></InstructorBanner>;
  return <LevelScreen {...props} calls={calls} links={links} banner={banner} progress={false} intros={false} coached={false} />;
}
