// The requests of Instructor Mode (/api/instructor): a lecturer's own game, apart from the
// student's, which the server keeps no log of. None carries a participant code (api.js).
// @ts-check
import { api, REPLACED } from "./api.js";

export const LEVELS = "/api/instructor/levels";

/** Where a lecturer's screens are: the level selection, and a level. */
export const links = {
  list: () => "#/instructor",
  /** @param {string} module @param {number} n */
  level: (module, n) => `#/instructor/${module}/${n}`,
};

/** What a level screen asks the server for, in the lecturer's game: see studentCalls. */
export function lecturerCalls() {
  /** @type {?number} the game this page is showing */
  let game = null;
  return {
    /** @param {string} level */
    reset: async (level) => {
      const r = await api("POST", "/api/instructor/reset", { level });
      game = r.game;
      return r;
    },
    state: async () => {
      const r = await api("GET", "/api/instructor/state");
      if (game !== null && r.game !== game) throw new Error(REPLACED);
      return r;
    },
    /** @param {string} line */
    command: (line) => api("POST", "/api/instructor/command", { line, game }),
    note: () => {}, // nothing is recorded
  };
}
