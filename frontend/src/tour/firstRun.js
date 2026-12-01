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

const TOUR_NOW = "intro.tour-now";

/** Settings' Replay the introduction: the next level opened starts with the tour. */
export function requestTour() {
  try {
    window.localStorage.removeItem(KEY);
    window.sessionStorage.setItem(TOUR_NOW, "1");
  } catch {
    // storage blocked: the scenario card shows instead (the flag above is cleared)
  }
}

/** Whether a tour was asked for; asking once is answered once. @returns {boolean} */
export function takeTourRequest() {
  try {
    const asked = window.sessionStorage.getItem(TOUR_NOW) === "1";
    window.sessionStorage.removeItem(TOUR_NOW);
    return asked;
  } catch {
    return false;
  }
}

export function markIntroSeen() {
  try {
    window.localStorage.setItem(KEY, "seen");
  } catch {
    // storage blocked: the card will show again next time, which is harmless
  }
}
