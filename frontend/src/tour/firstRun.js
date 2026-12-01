// Whether to show the scenario card (and offer the tour) when the page loads.
// The first visit shows it; after that it is remembered as seen in this browser.
// ?tour=1 always shows it (for demos) and ?tour=0 never does (for the UI checks).
// @ts-check

const KEY = "intro.v1";

/** @returns {boolean} */
export function introWanted() {
  const q = new URLSearchParams(window.location.search).get("tour");
  if (q === "1") return true;
  if (q === "0") return false;
  try {
    return window.localStorage.getItem(KEY) !== "seen";
  } catch {
    return true; // storage blocked: show it, it is only a card
  }
}

/** Show the scenario card again on the next level opened (Settings: Replay the introduction). */
export function clearIntro() {
  try {
    window.localStorage.removeItem(KEY);
  } catch {
    // nothing to clear
  }
}

export function markIntroSeen() {
  try {
    window.localStorage.setItem(KEY, "seen");
  } catch {
    // storage blocked: the card will show again next time, which is harmless
  }
}
