// The participant code for the study, asked for once per browser tab before anything else.
// It is kept in sessionStorage and sent with every request; "" means practice, when
// nothing is recorded.
// @ts-check

const KEY = "participant";
export const CODE = /^[A-Z0-9]{4,10}$/;
/** @type {?string} */
let fallback = null; // when storage is blocked: remembered for this page load only

/** The code, "" for practice, or null when the question has not been answered. @returns {?string} */
export function participant() {
  try {
    const kept = window.sessionStorage.getItem(KEY);
    return kept === null ? fallback : kept === "" || CODE.test(kept) ? kept : null;
  } catch {
    return fallback;
  }
}

/** @param {string} code a valid code, or "" for practice */
export function setParticipant(code) {
  fallback = code;
  try {
    window.sessionStorage.setItem(KEY, code);
  } catch {
    // storage blocked: the question comes back after a reload
  }
}
