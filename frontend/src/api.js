// Talks to the Python server. Same-origin in the demo; the dev server proxies /api.
// Every request carries this tab's session token, so the server knows whose game it is.
// The server numbers each game; this page sends the number of the game it started with
// its commands, so if a copy of this tab restarts the game, the server says so instead of
// this page silently showing the other one's game.
// @ts-check
import { participant } from "./participant.js";
import { sessionToken } from "./session.js";

/** @type {?number} the game this page is showing */
let game = null;

/** Whether this is a screen of Instructor Mode, which has no participant. */
const lecturing = () => window.location.hash.startsWith("#/instructor");

/**
 * @param {"GET"|"POST"} method
 * @param {string} path
 * @param {unknown} [body]
 */
export async function api(method, path, body) {
  /** @type {RequestInit} */
  const opts = { method, headers: { "X-Session": sessionToken() } };
  const code = lecturing() ? null : participant();
  if (code) opts.headers = { ...opts.headers, "X-Participant": code };
  if (body !== undefined) {
    opts.headers = { ...opts.headers, "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (res.status === 422) {
    throw new Error(path === "/api/command" ? "The server could not accept that line (max 200 characters)."
      : "The server could not accept that request.");
  }
  if (res.status === 403 || res.status === 404 || res.status === 409) {
    const { detail } = await res.json().catch(() => ({ detail: "" }));
    throw new Error(detail || (res.status === 409 ? REPLACED : `Server error ${res.status}.`));
  }
  if (!res.ok) throw new Error(`Server error ${res.status}.`);
  return res.json();
}

/** Check a participant code and attach it to this session. @param {string} code */
export const joinStudy = (code) => api("POST", "/api/session", { participant: code });

/**
 * Note something only the page knows about. It is only for the log, so a failure is ignored.
 * @param {"tour_open"|"briefing_open"|"summary_open"} type
 */
export const noteEvent = (type) => api("POST", "/api/event", { type }).catch(() => {});

/**
 * Start the level again.
 * @param {string} [level]
 * @param {"open"|"begin"|"restart"} [reason]  the level was opened, its introduction ended, or a restart
 * @returns {Promise<{snapshot: import("./types").Snapshot}>}
 */
export const resetGame = async (level = "arp-1", reason = "open") => {
  const r = await api("POST", "/api/reset", { level, reason });
  game = r.game;
  return r;
};

export const REPLACED = "This game was restarted from another tab or window, so this page is out of date. "
  + "Press Reset to start again here.";

/**
 * The live game's state. Refuses it if the game is no longer the one this page started.
 * @returns {Promise<{snapshot: import("./types").Snapshot}>}
 */
export const getState = async () => {
  const r = await api("GET", "/api/state");
  if (game !== null && r.game !== game) throw new Error(REPLACED);
  return r;
};

/**
 * @param {string} line
 * @returns {Promise<import("./types").CommandResponse>}
 */
export const sendCommand = (line) => api("POST", "/api/command", { line, game });

/**
 * Frames for the worked example. It never touches the live game.
 * @returns {Promise<import("./types").ExampleResponse>}
 */
export const getExample = () => api("POST", "/api/example");

/**
 * The next hint for a goal step (steps count from 1). The server sends them in order,
 * one at a time, and records each one.
 * @param {number} step
 * @returns {Promise<{step: number, level: number, total: number, text: string}>}
 */
export const getHint = (step) => api("POST", "/api/hint", { step, game });

/** What a level screen asks the server for: here, a student's own game. */
export const studentCalls = {
  reset: resetGame, state: getState, command: sendCommand, hint: getHint, example: getExample, note: noteEvent,
};
