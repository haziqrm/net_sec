// This browser tab's session: a random token, made on the first load and sent with every
// request, so the server keeps a game for this tab alone. It is kept in sessionStorage: a
// reload keeps the game's session, and a new tab starts another.
// @ts-check

const KEY = "session.token";
let fallback = ""; // when storage is blocked: a token for this page load only

function make() {
  // (crypto.randomUUID needs https; this works on plain http too.)
  return [...crypto.getRandomValues(new Uint8Array(16))].map((b) => b.toString(16).padStart(2, "0")).join("");
}

/** @returns {string} */
export function sessionToken() {
  try {
    const kept = window.sessionStorage.getItem(KEY);
    if (kept) return kept;
    const token = make();
    window.sessionStorage.setItem(KEY, token);
    return token;
  } catch {
    fallback = fallback || make();
    return fallback;
  }
}
