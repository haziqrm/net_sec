// A small hash router: the screen comes from the part of the address after #, so the
// browser's Back button works, a level can be linked to directly, and the server needs
// no catch-all route.
//
//   #/            main menu          #/arp      levels of a module
//   #/modules     module select      #/arp/1    a level
//   #/settings    settings           #/instructor        Instructor Mode's level selection
//                                    #/instructor/arp/1  a level in Instructor Mode
//   anything else: the main menu
// @ts-check
import { useCallback, useEffect, useRef, useState } from "react";

/**
 * @typedef {{name: "home"} | {name: "modules"} | {name: "settings"} |
 *           {name: "levels", module: string} | {name: "level", module: string, n: number} |
 *           {name: "instructor"} | {name: "instructor-level", module: string, n: number}} Route
 */

/** @param {string} hash @returns {Route} */
export function parseHash(hash) {
  const parts = hash.replace(/^#\/?/, "").split("/").filter(Boolean);
  if (parts.length === 0) return { name: "home" };
  if (parts[0] === "instructor") {
    const at = parseHash(parts.slice(1).join("/"));
    return at.name === "level" ? { ...at, name: "instructor-level" } : { name: "instructor" };
  }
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
  if (r.name === "instructor") return "#/instructor";
  if (r.name === "instructor-level") return `#/instructor/${r.module}/${r.n}`;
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

const MODULE = "module.last"; // the module last played, for this browser tab's session

/** @param {string} id */
export function rememberModule(id) {
  try {
    window.sessionStorage.setItem(MODULE, id);
  } catch {
    // storage blocked: Settings falls back to the first module
  }
}

/** The module last played in this session, or null. @returns {?string} */
export function lastModule() {
  try {
    return window.sessionStorage.getItem(MODULE);
  } catch {
    return null;
  }
}

const here = () => window.location.hash || "#/";

/**
 * The current route, kept in step with the address.
 *
 * ``guard.current``, when set, is asked before every change (links, Back, typed
 * addresses). If it returns true the old address is put back and ``onHeld`` gets the
 * address the user wanted; call the returned ``go(hash)`` to go there after all.
 * @param {{current: ?((to: string) => boolean)}} guard
 * @param {(to: string) => void} onHeld
 * @returns {{route: Route, go: (hash: string) => void}}
 */
export function useRoute(guard, onHeld) {
  const [route, setRoute] = useState(() => parseHash(window.location.hash));
  const current = useRef(here());
  const pass = useRef(false);
  const held = useRef(onHeld);
  held.current = onHeld;

  useEffect(() => {
    const onChange = () => {
      const to = here();
      if (to === current.current) return;
      if (!pass.current && guard.current && guard.current(to)) {
        window.history.pushState(null, "", current.current); // put the old address back
        held.current(to);
        return;
      }
      pass.current = false;
      current.current = to;
      setRoute(parseHash(to));
    };
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, [guard]);

  const go = useCallback((hash) => {
    pass.current = true;
    navigate(hash);
  }, []);
  return { route, go };
}
