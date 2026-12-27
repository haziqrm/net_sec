// The app shell: asks for the participant code first (screens/Start.jsx), then picks the screen from the address (see hooks/useRoute.js) and asks
// before leaving a level that is under way (commands typed, goal not met), because the
// game is lost on leaving.
//
// On every change of screen the page title is updated and focus moves to the screen's
// heading, so keyboard and screen-reader users start at the top of the new screen.
// A level that cannot be played sends you to its module's level selection; anything
// else unknown goes home. The screens of Instructor Mode are there only if the server offers
// it. They come without the start screen: a lecturer has no participant code.
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { useLevels } from "./hooks/useLevels.js";
import { redirect, rememberModule, useRoute } from "./hooks/useRoute.js";
import ConfirmDialog from "./components/ConfirmDialog.jsx";
import Instructor from "./screens/Instructor.jsx";
import InstructorLevel from "./screens/InstructorLevel.jsx";
import LevelScreen from "./screens/LevelScreen.jsx";
import Menu from "./screens/Menu.jsx";
import Modules from "./screens/Modules.jsx";
import Levels from "./screens/Levels.jsx";
import Settings from "./screens/Settings.jsx";
import Start from "./screens/Start.jsx";
import { participant } from "./participant.js";

const PRODUCT = "Network Security Playground";
// The page title of each screen outside a level (a level sets its own).
const TITLES = { menu: PRODUCT, modules: `Choose your module · ${PRODUCT}`, levels: `Level Selection · ${PRODUCT}`,
  start: `Start · ${PRODUCT}`, settings: `Settings · ${PRODUCT}`, instructor: `Instructor Mode · ${PRODUCT}` };

export default function App() {
  const guard = useRef(null); // set by the level screen while a game is under way
  const [leaving, setLeaving] = useState(null); // the address held for the confirm
  const { route, go } = useRoute(guard, setLeaving);
  const lecturing = route.name === "instructor" || route.name === "instructor-level";
  const levelId = route.name === "level" || route.name === "instructor-level" ? `${route.module}-${route.n}` : null;
  const { modules, instructor, error } = useLevels();
  // The server's list says what can be played. If it cannot be fetched, the level screen
  // opens anyway: it shows the error.
  const waiting = (!!levelId || lecturing) && !modules && !error;
  const playable = !!levelId && (!!error || !!(modules && modules.some((m) =>
    m.levels.some((l) => l.id === levelId && l.status === "available"))));
  const [asked, setAsked] = useState(() => participant() !== null); // the start screen is done
  const screen = lecturing ? (!instructor ? null : !levelId ? "instructor" : playable ? "instructor-level" : null)
    : !asked ? "start" : route.name === "home" ? "menu" : route.name === "modules" ? "modules"
    : route.name === "levels" ? "levels" : route.name === "settings" ? "settings" : playable ? "level" : null;

  // Not built yet (or not playable): go somewhere that is.
  useEffect(() => {
    if (screen || waiting) return;
    redirect(lecturing && instructor ? "#/instructor" : route.name === "level" ? `#/${route.module}` : "#/");
  }, [screen, waiting, route, lecturing, instructor]);
  useEffect(() => { if (playable && !lecturing) rememberModule(route.module); }, [playable, lecturing, route]);

  // A change of screen (not the first load): title, then focus on the heading.
  const first = useRef(true);
  const key = screen === "level" ? levelId : screen === "instructor-level" ? `instructor-${levelId}` : screen === "levels" ? `levels-${route.module}` : screen;
  useLayoutEffect(() => {
    if (!screen) return;
    if (TITLES[screen]) document.title = TITLES[screen];
    if (first.current) { first.current = false; return; }
    document.getElementById("page-title")?.focus();
  }, [key]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <>
      {screen === "start" && <Start onDone={() => setAsked(true)} />}
      {screen === "menu" && <Menu />}
      {screen === "modules" && <Modules />}
      {screen === "levels" && <Levels key={route.module} module={route.module} />}
      {screen === "settings" && <Settings />}
      {screen === "level" && (
        <LevelScreen key={levelId} levelId={levelId} route={route} guard={guard} arrived={!first.current} />
      )}
      {screen === "instructor" && <Instructor />}
      {screen === "instructor-level" && (
        <InstructorLevel key={levelId} levelId={levelId} route={route} guard={guard} arrived={!first.current} />
      )}
      <ConfirmDialog
        id="leave"
        open={!!leaving}
        title="Leave this level?"
        text="Your game so far will be lost. The level starts again from the beginning next time you open it."
        confirmLabel="Leave level"
        onConfirm={() => { const to = leaving; setLeaving(null); go(to); }}
        onClose={() => setLeaving(null)}
      />
    </>
  );
}
