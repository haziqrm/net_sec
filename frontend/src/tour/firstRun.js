// Whether to show the scenario card when a level opens, and whether it offers the tour.
//
// The card shows the first time each level is opened in a session (this browser tab,
// kept in sessionStorage), so a shared lab machine starts fresh for the next student.
// On the first level of a session it also asks whether you want a guide to the screen
// (the interface tour); on later levels it only sets out the scenario.
// ?tour=1 always shows the card with the guide (for demos) and ?tour=0 never shows it
// (for the UI checks).
// @ts-check

const SEEN = "intro.seen"; // level ids whose card has been shown this session
const TOUR_NOW = "intro.tour-now";

// The old flag kept the card away for good, in localStorage; it is no longer used.
try {
  window.localStorage.removeItem("intro.v1");
} catch {
  // storage blocked: nothing to remove
}

const query = () => new URLSearchParams(window.location.search).get("tour");

/** @returns {string[]} */
function seen() {
  try {
    const v = JSON.parse(window.sessionStorage.getItem(SEEN) || "[]");
    return Array.isArray(v) ? v : [];
  } catch {
    return [];
  }
}

/** Whether to show the scenario card for this level now. @param {string} levelId */
export function introWanted(levelId) {
  if (query() === "1") return true;
  if (query() === "0") return false;
  return !seen().includes(levelId);
}

/** Whether the card offers the guide: only on the first level of the session. */
export function tourOffered() {
  return query() === "1" || seen().length === 0;
}

/** @param {string} levelId */
export function markIntroSeen(levelId) {
  const s = seen();
  if (s.includes(levelId)) return;
  try {
    window.sessionStorage.setItem(SEEN, JSON.stringify([...s, levelId]));
  } catch {
    // storage blocked: the card will show again next time, which is harmless
  }
}

/** Settings' Replay the introduction: the next level opened starts with the tour. */
export function requestTour() {
  try {
    window.sessionStorage.setItem(TOUR_NOW, "1");
  } catch {
    // storage blocked: nothing happens beyond opening the level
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
