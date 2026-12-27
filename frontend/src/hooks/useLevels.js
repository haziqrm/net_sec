// The modules and levels the menus are built from (GET /api/levels), fetched once per
// page load and shared by every screen. Text not written yet arrives as null and is
// never shown. The list also says whether the server offers Instructor Mode, which has a
// list of its own.
// @ts-check
import { useEffect, useState } from "react";
import { api } from "../api.js";

/**
 * @typedef {{id: string, number: number, title: ?string, blurb: ?string, status: string, tier: string}} LevelInfo
 * @typedef {{id: string, title: string, blurb: ?string, order: number, status: string, levels: LevelInfo[]}} ModuleInfo
 * @typedef {{modules: ModuleInfo[], instructor?: boolean}} LevelList
 */

/** @type {Record<string, Promise<LevelList>>} */
const loading = {};

/** @param {string} path @returns {Promise<LevelList>} */
function load(path) {
  loading[path] = loading[path] || api("GET", path).catch((e) => { delete loading[path]; throw e; });
  return loading[path];
}

/** @param {string} [path] @returns {{modules: ?ModuleInfo[], instructor: boolean, error: ?string}} */
export function useLevels(path = "/api/levels") {
  const [list, setList] = useState(/** @type {?LevelList} */ (null));
  const [error, setError] = useState(/** @type {?string} */ (null));
  useEffect(() => {
    let live = true;
    load(path).then((r) => { if (live) setList(r); }, (e) => { if (live) setError(e.message); });
    return () => { live = false; };
  }, [path]);
  return { modules: list && list.modules, instructor: !!list && list.instructor === true, error };
}
