// Shapes of the data the Python server sends. Documentation only: nothing here runs.
// They match playground/server/view.py (snapshot, run_line, build_replay).

/**
 * @typedef {Object} Level
 * @property {string} id            e.g. "arp-1"
 * @property {string} title         e.g. "ARP Level 1: Man in the middle"
 * @property {string[]} briefing    one paragraph per item
 * @property {string} goal_text
 * @property {string[]} allowed     commands allowed in the level
 * @property {string[][]} hints      per goal step: [nudge, pointer, command shape]; `code` in backticks
 */

/**
 * @typedef {Object} ArpRow
 * @property {string} ip
 * @property {string} mac            full MAC; the map shows it shortened
 * @property {?string} owner         host that really has this MAC, or null
 * @property {boolean} locked        static entry
 * @property {boolean} changed       differs from the previous snapshot
 */

/**
 * @typedef {Object} Host
 * @property {string} name           "victim" | "gateway" | "attacker"
 * @property {string} role           label, e.g. "attacker (you)"
 * @property {string} ip
 * @property {string} mac
 * @property {number} x              level layout position (the map uses its own places)
 * @property {number} y
 * @property {ArpRow[]} arp
 */

/**
 * @typedef {Object} Link
 * @property {string} a
 * @property {string} b
 * @property {"normal"|"bypassed"|"idle"|"poisoned"|"intercepted"} state
 * @property {?string} label
 */

/**
 * @typedef {Object} GoalStep
 * @property {string} text
 * @property {boolean} met
 */

/**
 * @typedef {Object} Goal
 * @property {string} text
 * @property {boolean} met
 * @property {GoalStep[]} steps
 */

/**
 * @typedef {Object} Snapshot
 * @property {Level} level
 * @property {Host[]} hosts
 * @property {Link[]} links
 * @property {number} captured_count
 * @property {Goal} goal
 * @property {boolean} teaching_view
 * @property {boolean} defence
 * @property {number} clock
 */

/**
 * @typedef {Object} TraceStep
 * @property {string} check
 * @property {boolean|string|number} result
 */

/**
 * @typedef {Object} GameEvent
 * @property {string} kind           e.g. "sent", "accepted", "rejected", "intercepted"
 * @property {string} text
 * @property {?string} host
 * @property {string} why            one sentence, may be empty
 * @property {TraceStep[]} trace
 */

/**
 * @typedef {Object} Animation
 * @property {string} from           host name
 * @property {string} to             host name
 * @property {"arp"|"traffic"} kind
 * @property {string} outcome        "accepted" | "rejected" | "delivered" | "intercepted" | ...
 * @property {string} label
 */

/**
 * @typedef {Object} Feedback
 * @property {"success"|"info"|"warn"|"error"} level
 * @property {string} message
 * @property {?string} hint
 */

/**
 * Response of POST /api/command; also one frame of a replay.
 * @typedef {Object} CommandResponse
 * @property {"ok"|"empty"|"parse"|"unknown"|"not_allowed"|"usage"|"error"} status
 * @property {string[]} output       terminal lines
 * @property {GameEvent[]} events
 * @property {Animation[]} animations
 * @property {Feedback} feedback
 * @property {Snapshot} snapshot
 */

/**
 * @typedef {CommandResponse & {line: string, caption?: string, result?: string}} ReplayFrame
 */

/**
 * Response of POST /api/replay.
 * @typedef {Object} ReplayResponse
 * @property {"defended"|"example"} mode
 * @property {"yours"|"recorded"|"walkthrough"} source
 * @property {string[]} lines
 * @property {Snapshot} start
 * @property {ReplayFrame[]} frames
 * @property {boolean} goal_met
 * @property {string} summary
 */

/**
 * What the student has found out: own address (ip addr), other hosts (arp-scan -l).
 * ``scan`` may list the hosts revealed so far (the worked example reveals them one at
 * a time). null means show everything (the defended replay).
 * @typedef {?{self: boolean, scan: boolean|string[]}} Reveal
 */

export {};
