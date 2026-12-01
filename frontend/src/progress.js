// Which levels have been completed, for this browser tab's session only
// (sessionStorage): a shared lab machine starts fresh for the next student.
// @ts-check

const KEY = "progress.v1";

/** @returns {string[]} */
function read() {
  try {
    const v = JSON.parse(window.sessionStorage.getItem(KEY) || "[]");
    return Array.isArray(v) ? v.filter((x) => typeof x === "string") : [];
  } catch {
    return [];
  }
}

/** @param {string} id */
export function isCompleted(id) {
  return read().includes(id);
}

/** @param {string} id */
export function markCompleted(id) {
  const done = read();
  if (done.includes(id)) return;
  try {
    window.sessionStorage.setItem(KEY, JSON.stringify([...done, id]));
  } catch {
    // storage blocked: the tick just won't show
  }
}

export function resetProgress() {
  try {
    window.sessionStorage.removeItem(KEY);
  } catch {
    // nothing to clear
  }
}
