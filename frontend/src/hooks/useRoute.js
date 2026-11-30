// A small hash router: the screen comes from the part of the address after #, so the
// browser's Back button works, a level can be linked to directly, and the server needs
// no catch-all route.
//
//   #/            main menu          #/arp      levels of a module
//   #/modules     module select      #/arp/1    a level
//   #/settings    settings           anything else: the main menu
// @ts-check
import { useEffect, useState } from "react";

/**
 * @typedef {{name: "home"} | {name: "modules"} | {name: "settings"} |
 *           {name: "levels", module: string} | {name: "level", module: string, n: number}} Route
 */

/** @param {string} hash @returns {Route} */
export function parseHash(hash) {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts.length === 0) return { name: "home" };
  if (parts.length === 1 && parts[0] === "modules") return { name: "modules" };
  if (parts.length === 1 && parts[0] === "settings") return { name: "settings" };
  if (parts.length === 1 && /^[a-z]+$/.test(parts[0])) return { name: "levels", module: parts[0] };
  if (parts.length === 2 && /^[a-z]+$/.test(parts[0]) && /^[1-9]\d?$/.test(parts[1])) {
    return { name: "level", module: parts[0], n: Number(parts[1]) };
  }
  return { name: "home" };
}

/** The address of a route, for links. @param {Route} r */
export function hashFor(r) {
  if (r.name === "modules" || r.name === "settings") return `#/${r.name}`;
  if (r.name === "levels") return `#/${r.module}`;
  if (r.name === "level") return `#/${r.module}/${r.n}`;
  return "#/";
}

/** Go to an address: a new history entry, so Back returns. @param {string} hash */
export function navigate(hash) {
  window.location.hash = hash;
}

/** Replace the current address without a new history entry. @param {string} hash */
export function redirect(hash) {
  window.history.replaceState(null, "", hash);
  window.dispatchEvent(new HashChangeEvent("hashchange"));
}

/** @returns {Route} the current route, kept in step with the address. */
export function useRoute() {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  useEffect(() => {
    const onChange = () => setRoute(parseHash(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  return route;
}
