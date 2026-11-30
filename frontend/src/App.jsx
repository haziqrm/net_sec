// The app shell: picks the screen from the address (see hooks/useRoute.js) and asks
// before leaving a level that is under way (commands typed, goal not met), because the
// game is lost on leaving. For now every address opens ARP Level 1, the only level.
import { useEffect, useRef, useState } from "react";
import { redirect, useRoute } from "./hooks/useRoute.js";
import ConfirmDialog from "./components/ConfirmDialog.jsx";
import LevelScreen from "./screens/LevelScreen.jsx";

const PLAYABLE = { "arp-1": true };

export default function App() {
  const guard = useRef(null); // set by the level screen while a game is under way
  const [leaving, setLeaving] = useState(null); // the address held for the confirm
  const { route, go } = useRoute(guard, setLeaving);
  const levelId = route.name === "level" ? `${route.module}-${route.n}` : null;
  const playable = levelId && PLAYABLE[levelId];

  useEffect(() => {
    if (!playable) redirect("#/arp/1");
  }, [playable]);

  return (
    <>
      {playable && <LevelScreen key={levelId} levelId={levelId} route={route} guard={guard} />}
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
