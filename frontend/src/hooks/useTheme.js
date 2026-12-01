// Dark/light theme for the level's quick switch. The inline script in index.html has
// already set data-theme before the first paint; this keeps React in step with it and
// saves the choice (Settings also offers "system", see prefs.js).
// @ts-check
import { useCallback, useEffect, useState } from "react";
import { setTheme as saveTheme } from "../prefs.js";

const current = () => (document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark");

export function useTheme() {
  const [theme, setTheme] = useState(current);

  const toggle = useCallback(() => {
    const next = current() === "light" ? "dark" : "light";
    saveTheme(next);
    setTheme(next);
  }, []);

  // Pause the background animation while the tab is hidden.
  useEffect(() => {
    const onVisibility = () => document.documentElement.classList.toggle("paused", document.hidden);
    document.addEventListener("visibilitychange", onVisibility);
    return () => document.removeEventListener("visibilitychange", onVisibility);
  }, []);

  return { theme, toggle };
}
