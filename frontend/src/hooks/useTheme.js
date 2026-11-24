// Dark/light theme. The inline script in index.html has already set data-theme before
// the first paint; this keeps React in step with it and saves the choice.
// @ts-check
import { useCallback, useEffect, useState } from "react";

const current = () => (document.documentElement.getAttribute("data-theme") === "light" ? "light" : "dark");

export function useTheme() {
  const [theme, setTheme] = useState(current);

  const toggle = useCallback(() => {
    const next = current() === "light" ? "dark" : "light";
    document.documentElement.setAttribute("data-theme", next);
    try {
      localStorage.setItem("theme", next);
    } catch (e) {
      /* storage blocked: the theme lasts this page only */
    }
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
