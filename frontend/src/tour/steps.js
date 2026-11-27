// The interface tour: one step per part of the screen. It teaches the interface, not
// the security content, so the same steps serve every level. A level can replace a
// step's text through its ``tour_notes`` (by step id), and a step whose target is not
// on the page is left out.
// @ts-check

/**
 * @typedef {{kind: "command", line: string} | {kind: "hover"}} TourWait
 *   What an interactive step waits for: a command typed in the terminal, or the host
 *   details opened (hover, focus or tap). Interactive steps can always be skipped.
 * @typedef {{id: string, target: string, title: string, body: string,
 *   wait?: TourWait, done?: string, pad?: number}} TourStep
 *   ``target`` is a CSS selector; when it matches several elements the spotlight
 *   covers them all. ``done`` replaces the body once the wait is over.
 */

/** @type {TourStep[]} */
export const INTERFACE_TOUR = [
  {
    id: "goal",
    target: "#goal-line",
    title: "Your goal",
    body: "What you need to do in this level. It gets a tick when you have done it.",
  },
  {
    id: "map",
    target: ".map-wrap",
    title: "The network map",
    body: "The machines on this network and the cables between them. Whatever your commands do shows up here.",
  },
];

/**
 * The steps for a level: its notes applied, and only those whose target is on the page.
 * @param {TourStep[]} steps
 * @param {Record<string, string>} [notes]
 * @returns {TourStep[]}
 */
export function stepsFor(steps, notes = {}) {
  return steps
    .map((s) => (notes[s.id] ? { ...s, body: notes[s.id] } : s))
    .filter((s) => document.querySelector(s.target));
}
