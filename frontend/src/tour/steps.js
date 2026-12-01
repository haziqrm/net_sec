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
 *   wait?: TourWait, done?: string, readOnly?: string, pad?: number}} TourStep
 *   ``target`` is a CSS selector; when it matches several elements the spotlight
 *   covers them all. ``done`` replaces the body once the wait is over. ``readOnly`` is
 *   the step's text in the read-only tour, which has no waits.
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
  {
    id: "hosts",
    target: "#layer-nodes .node",
    title: "The machines",
    body: "YOU, the victim and the gateway. Their addresses show ? until you discover them. "
      + "Hover over one (or tab to it, or tap it) to see its details.",
    wait: { kind: "hover" },
    done: "Those are its details. They fill in as you discover more.",
    readOnly: "YOU, the victim and the gateway. Their addresses show ? until you discover them. "
      + "Hover over one (or tab to it, or tap it) to see its details.",
  },
  {
    id: "arp-card",
    target: "#badge-victim",
    title: "The victim's ARP table",
    body: "Part of the victim's own state, shown so you can follow what happens to it.",
  },
  {
    id: "terminal",
    target: "#term, #term-form",
    title: "The terminal",
    body: "Type commands here and press Enter. Try typing help.",
    wait: { kind: "command", line: "help" },
    done: "That is the list of commands for this level. help <command> shows how to use one.",
    readOnly: "Type commands here and press Enter. help lists the commands for this level, "
      + "and help <command> shows how to use one.",
  },
  {
    id: "keys",
    target: "#hint-btn, #example-btn, #reset-btn",
    title: "Hint, Worked Example, Reset",
    body: "Hint gives a nudge when you are stuck, a little more each time. Worked Example shows "
      + "the whole solution step by step. Reset starts the level again.",
  },
  {
    id: "log",
    target: "#log",
    title: "The event log",
    body: "Everything that happens, in order, with the time since the level started. "
      + "Click a line to see why it happened.",
  },
  {
    id: "defence",
    target: "#defence-switch",
    title: "The defence switch",
    body: "Once you have won, turn this on and try the same attack against a defence.",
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

/**
 * The same steps for the read-only tour (the "?" button and the briefing's link): no
 * step waits for the student, so every step is Next only and the page cannot be used
 * while it runs.
 * @param {TourStep[]} steps
 * @returns {TourStep[]}
 */
export function readOnly(steps) {
  return steps.map(({ wait, done, readOnly: text, ...s }) => (text ? { ...s, body: text } : s));
}
