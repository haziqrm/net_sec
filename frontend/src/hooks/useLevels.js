// The modules and levels the menus are built from (GET /api/levels), fetched once per
// page load and shared by every screen. Text not written yet arrives as null and is
// never shown.
// @ts-check
import { useEffect, useState } from "react";
import { api } from "../api.js";

/**
 * @typedef {{id: string, number: number, title: ?string, blurb: ?string, status: string, tier: string}} LevelInfo
 * @typedef {{id: string, title: string, blurb: ?string, order: number, status: string, levels: LevelInfo[]}} ModuleInfo
 */

/** @type {?Promise<ModuleInfo[]>} */
let loading = null;

/** @returns {Promise<ModuleInfo[]>} */
function load() {
  if (!loading) {
    loading = api("GET", "/api/levels").then((r) => r.modules).catch((e) => { loading = null; throw e; });
  }
  return loading;
}

/** @returns {{modules: ?ModuleInfo[], error: ?string}} */
export function useLevels() {
  const [modules, setModules] = useState(/** @type {?ModuleInfo[]} */ (null));
  const [error, setError] = useState(/** @type {?string} */ (null));
  useEffect(() => {
    let live = true;
    load().then((m) => { if (live) setModules(m); }, (e) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, []);
  return { modules, error };
}
