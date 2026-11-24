// Talks to the Python server. Same-origin in the demo; the dev server proxies /api.
// @ts-check

/**
 * @param {"GET"|"POST"} method
 * @param {string} path
 * @param {unknown} [body]
 */
export async function api(method, path, body) {
  /** @type {RequestInit} */
  const opts = { method, headers: {} };
  if (body !== undefined) {
    opts.headers = { "Content-Type": "application/json" };
    opts.body = JSON.stringify(body);
  }
  const res = await fetch(path, opts);
  if (res.status === 422) throw new Error("The server could not accept that line (max 200 characters).");
  if (!res.ok) throw new Error(`Server error ${res.status}.`);
  return res.json();
}

/** @returns {Promise<{snapshot: import("./types").Snapshot}>} */
export const resetGame = () => api("POST", "/api/reset");

/** @returns {Promise<{snapshot: import("./types").Snapshot}>} */
export const getState = () => api("GET", "/api/state");

/**
 * @param {string} line
 * @returns {Promise<import("./types").CommandResponse>}
 */
export const sendCommand = (line) => api("POST", "/api/command", { line });

/** @returns {Promise<import("./types").ReplayResponse>} */
export const getReplay = () => api("POST", "/api/replay");
