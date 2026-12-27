// The requests of Instructor Mode (/api/instructor): a lecturer's own game, apart from the
// student's, which the server keeps no log of. None carries a participant code (api.js).
// @ts-check
import { api, REPLACED } from "./api.js";

const BASE = "/api/instructor";
export const LEVELS = `${BASE}/levels`;

/** Where a lecturer's screens are: the level selection, and a level. */
export const links = {
  list: () => "#/instructor",
  /** @param {string} module @param {number} n */
  level: (module, n) => `#/instructor/${module}/${n}`,
};

/**
 * @typedef {{text: string, met: boolean, hints: string[]}} GuideStep
 * @typedef {{goal: {text: string, met: boolean, steps: GuideStep[]}, solution: string[], next: ?number, warning: ?string}} Guide
 * @typedef {{edited: boolean, edits: {text: string}[], notice: ?string, defences: {n: number, name: string, on: boolean}[]}} About
 *   what the server says beside the game: how it was edited, and the level's defences
 */

/** How the step player shows the recorded solution: see EXAMPLE in LevelScreen.jsx. */
const REPLAY = {
  name: "Replay", tag: "REPLAY", cls: "example", prompt: "[replay] attacker#",
  intro: "The recorded solution, on a copy that starts as the level does now. Your game stays as it is.",
};

/**
 * What a level screen asks the server for, in the lecturer's game (see studentCalls), and what
 * only a lecturer can do.
 * @param {(now: {about: About, guide: Guide, response: any}) => void} onAnswer
 *   told after each answer about the game
 */
export function lecturerCalls(onAnswer) {
  /** @type {?number} the game this page is showing */
  let game = null;
  let reveal = false;

  // Only the state can come with every address, so while they are shown it is asked for again
  // after each other answer.
  const state = () => api("GET", `${BASE}/state${reveal ? "?reveal=true" : ""}`);

  /** Pass on an answer about the live game, with the guide as it is after it. @param {any} answer */
  const heard = async (answer) => {
    game = answer.game;
    const [seen, guide] = await Promise.all([reveal ? state() : answer, api("GET", `${BASE}/guide`)]);
    const { edited, edits, notice, defences } = answer;
    onAnswer({ about: { edited, edits, notice, defences }, guide, response: answer });
    return { ...answer, snapshot: seen.snapshot };
  };
  /** @param {string} path @param {object} [body] */
  const send = async (path, body = {}) => heard(await api("POST", BASE + path, { ...body, game }));

  /** @param {number} step */
  const replayed = (step) => api("GET", `${BASE}/replay?step=${step}`);

  return {
    /** @param {string} level */
    reset: async (level) => heard(await api("POST", `${BASE}/reset`, { level })),
    state: async () => {
      const answer = await state();
      if (game !== null && answer.game !== game) throw new Error(REPLACED);
      return heard(answer);
    },
    /** @param {string} line */
    command: (line) => send("/command", { line }),
    /** The solution's steps, on a copy, as the step player takes them. */
    example: async () => {
      const start = await replayed(0);
      const frames = await Promise.all(Array.from({ length: start.total }, (_, i) => replayed(i + 1)));
      return {
        start: start.snapshot, as: REPLAY, summary: frames[frames.length - 1].end.ending,
        frames: frames.map((f) => ({ ...f, title: f.line, caption: "", result: f.feedback.message })),
      };
    },
    note: () => {}, // nothing is recorded

    /** Turn the level's defence number ``n`` on or off. @param {number} n @param {boolean} on */
    defence: (n, on) => send("/defence", { on, defence: n }),
    /** Start again, with the level as it was edited. */
    undo: () => send("/undo"),
    /** Run the solution's next line in the live game. @param {boolean} anyway */
    next: (anyway) => send("/replay/next", { anyway }),
    /** Show every address, or only those that were found. @param {boolean} on */
    reveal: async (on) => {
      reveal = on;
      return heard(await state());
    },
  };
}
