// Shapes of the data the Python server sends. Documentation only: nothing here runs.
// They match playground/server/view.py (snapshot, run_line, build_example).

/**
 * @typedef {Object} Level
 * @property {string} id            e.g. "arp-1"
 * @property {string} title         e.g. "ARP Level 1: Man in the middle"
 * @property {?string} briefing     something new to read before the level, on a card of its own
 * @property {{text: string, scene: string[]}} intro   the scenario card
 * @property {string} goal_text
 * @property {{name: string, template: string, help: string}[]} commands  in the order to list them
 * @property {number[]} hint_counts  hints per goal step; the text comes from POST /api/hint
 * @property {boolean} has_example   the level has a worked example
 * @property {?Defence} defence     what the level is played against, if anything
 * @property {Defence[]} [more_defences]  other defences beside it; left out if there are none
 * @property {string} [find_tip]    shown for a host not discovered yet, instead of the usual tip
 */

/**
 * All of its wording comes from the level.
 * @typedef {Object} Defence
 * @property {string} name
 * @property {string} line           what it does, in one line
 * @property {"prevent"|"detect"|"protect"} label
 */

/**
 * @typedef {Object} ArpRow
 * @property {string} ip            "?" for an address not discovered yet
 * @property {string} mac            full MAC; the map shows it shortened
 * @property {?string} owner         host that really has this MAC, or null
 * @property {boolean} wrong         the MAC is not the one that owns this IP
 * @property {boolean} locked        static entry
 * @property {boolean} changed       differs from the previous snapshot
 */

/**
 * @typedef {Object} Host
 * @property {string} name           "victim" | "gateway" | "attacker"
 * @property {string} role           label, e.g. "attacker (you)"
 * @property {string} ip
 * @property {?string} mac         null for a host on another network
 * @property {ArpRow[]} arp
 * @property {boolean} known         its addresses have been discovered; if not they are "?"
 */

/**
 * @typedef {Object} Link
 * @property {string} id            a cable in the topology
 * @property {"normal"|"bypassed"|"idle"|"poisoned"|"intercepted"|"waiting"|"connected"|"refused"} state
 * @property {?string} label
 */

/**
 * @typedef {Object} TopologyHost
 * @property {string} id
 * @property {string} name
 * @property {string} role
 * @property {string} ip
 * @property {string} mac
 * @property {"laptop"|"router"|"server"|"hood"|"hosts"} icon
 * @property {number} x              the host's middle, in map units
 * @property {number} y
 * @property {boolean} show_table    its ARP table is shown on the map
 * @property {{count: number, broadcast: string}} [group]   it stands for several hosts, and ``ip`` is their range
 */

/**
 * The layout of a map with more hosts than usual, in map units.
 * @typedef {Object} MapPlan
 * @property {number} width
 * @property {number} height
 * @property {[number, number, number]} label   the strip for a moving packet's label: left, right, y
 * @property {Record<string, [number, number]>} cards   each ARP card's top left corner
 */

/**
 * What the map is drawn from. A cable ends at a host or a junction.
 * @typedef {Object} Topology
 * @property {TopologyHost[]} hosts
 * @property {{id: string, x: number, y: number}[]} junctions
 * @property {{id: string, a: string, b: string}[]} links
 * @property {MapPlan} [plan]        left out on the usual map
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
 * @typedef {Object} Frame
 * @property {number} n
 * @property {string} src
 * @property {string} dst           an IP, or "broadcast"
 * @property {string} type          "ARP", "ICMP", "HTTP" or "TCP"
 * @property {string} payload
 * @property {boolean} broadcast
 * @property {boolean} encrypted
 * @property {?("forwarded"|"dropped")} fate   what you did with a frame meant for someone else
 * @property {number} [port]        this and the rest only on a TCP frame: the server's port
 * @property {string} [flags]       such as "SYN/ACK"
 * @property {number} [seq]
 * @property {?number} [ack]
 * @property {?string} [data]
 * @property {number} [count]       how many packets the row stands for, if more than one
 * @property {number} [sources]     how many different sources they have, if more than one
 */

/**
 * A server's half-open connections.
 * @typedef {Object} TcpServer
 * @property {string} name
 * @property {number} queue_size
 * @property {number} lifetime      ticks until it gives up on one
 * @property {{ip: string, port: number, age: number}[]} half_open   oldest first
 * @property {number} connections   how many are open
 * @property {number} [limit]       this and blocked only on a server with a blocklist: how many one address may hold
 * @property {string[]} [blocked]   the addresses it has blocked, oldest first
 * @property {boolean} [cookies]    it uses SYN cookies, and keeps no half-open connections
 */

/**
 * A link that carries only so many packets a tick, and what it has carried in this one.
 * @typedef {Object} Limit
 * @property {string} name          whose link it is
 * @property {"out"|"in"} way       what the host sends, or what reaches it
 * @property {number} limit
 * @property {number} used
 * @property {number} lost          how many packets found it full
 */

/**
 * An address monitor. Addresses not discovered yet are "?", as in the ARP tables.
 * @typedef {Object} Monitor
 * @property {{ip: string, mac: string}[]} records   the pairs it has on record
 * @property {{n: number, kind: string, ip: string, old_mac: string, new_mac: string}[]} alarms   newest last
 */

/**
 * @typedef {Object} Snapshot
 * @property {Level} level
 * @property {Topology} topology
 * @property {string} player         your own host's name
 * @property {Host[]} hosts
 * @property {Link[]} links
 * @property {number} [captured_count]   left out where capturing is no part of the goal
 * @property {TcpServer[]} [tcp]    the servers whose queue the level shows
 * @property {Limit[]} [limits]     on a level that limits a link
 * @property {{src: string, dst: string, state: "waiting"|"connected"|"refused", reason: ?string}[]} [flows]
 *   the level's TCP connections and how each went last
 * @property {?Monitor} monitor     on a level with an address monitor
 * @property {Goal} goal
 * @property {?{rows: {label: string, text: string}[], next: string}} summary   once the level is won
 * @property {Frame[]} frames       what your network card saw, oldest first
 * @property {boolean} forwarding   you pass on what you intercept
 * @property {{state: string, text: string}} status   the line under the map
 * @property {boolean} teaching_view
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
 * @property {"arp"|"echo"|"traffic"|"tcp"} kind
 * @property {string} outcome        "accepted" | "rejected" | "delivered" | "intercepted" | ...
 * @property {string} label
 * @property {number} [count]        on a TCP packet or a ping that can claim a source: how many it stands for
 * @property {string[]} path         every host and junction it passes, ends included
 */

/**
 * @typedef {Object} Feedback
 * @property {"success"|"info"|"warn"|"error"} level
 * @property {string} message
 * @property {?string} hint
 */

/**
 * Response of POST /api/command; also one frame of the worked example.
 * @typedef {Object} CommandResponse
 * @property {"ok"|"empty"|"parse"|"unknown"|"not_allowed"|"usage"|"error"} status
 * @property {string[]} output       terminal lines
 * @property {GameEvent[]} events
 * @property {Animation[]} animations
 * @property {Feedback} feedback
 * @property {Snapshot} snapshot
 */

/**
 * @typedef {CommandResponse & {line: string, title: string, caption: string, result: string,
 *   notes: {part: string, meaning: string}[], packet_label: string, spot: string[]}} ExampleFrame
 */

/**
 * Response of POST /api/example.
 * @typedef {Object} ExampleResponse
 * @property {string[]} lines
 * @property {Snapshot} start
 * @property {ExampleFrame[]} frames
 * @property {boolean} goal_met
 * @property {string} summary
 */

export {};
