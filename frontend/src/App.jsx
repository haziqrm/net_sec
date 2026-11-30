// The app shell: picks the screen from the address (see hooks/useRoute.js).
// For now every address opens ARP Level 1, the only playable level.
import { useEffect } from "react";
import { redirect, useRoute } from "./hooks/useRoute.js";
import LevelScreen from "./screens/LevelScreen.jsx";

const PLAYABLE = { "arp-1": true };

export default function App() {
  const route = useRoute();
  const levelId = route.name === "level" ? `${route.module}-${route.n}` : null;
  const playable = levelId && PLAYABLE[levelId];

  useEffect(() => {
    if (!playable) redirect("#/arp/1");
  }, [playable]);

  return playable ? <LevelScreen key={levelId} levelId={levelId} /> : null;
}
