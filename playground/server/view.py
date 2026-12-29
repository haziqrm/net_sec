"""Turns shell sessions into JSON for the browser: snapshot, changes, animations, feedback.

Everything here is pure, and works for any level: who sent what to whom comes from the
engine's events, and who matters from the level's data (``Level.flows``). Nothing here
looks at the arguments of a command.
"""

from __future__ import annotations

import re
import shlex
from dataclasses import replace
from typing import Any, Callable, Dict, Iterable, List, Mapping, Optional, Tuple

from playground.engine.actions import RANDOM_SOURCE
from playground.engine.edits import Edit, LockEntry, SetEncryption, SetMonitor, SetTcp
from playground.engine.events import Event
from playground.engine.goals import check_goal
from playground.engine.protocols.link import carries
from playground.engine.state import BROADCAST, Frame, Host, Network, TcpStack
from playground.levels.level import PREVENT, PROTECT, Defence, Level, possessive
from playground.shell.commands.arp import ip_key
from playground.shell.commands.ping import PING_WHY
from playground.shell.commands.tcp import TCP_WHY
from playground.shell.registry import COMMANDS, EXIT_MARKER
from playground.shell.session import STATUS_OK, Session

Json = Dict[str, Any]

NOTHING_CHANGED = "Nothing changed on the network."
INTERCEPT_LABEL = "not forwarded"  # on your cable, when you keep what you intercept

# Events that are a host's answer to an ARP packet, and those that are traffic.
ARP_VERDICTS = ("accepted", "rejected", "ignored")
BLOCKS = ("blocked", "syn_blocked", "ack_blocked")  # a server's blocklist at work
COOKIES = ("cookie", "syn_cookies")  # a server that answers and keeps nothing
ECHOES = ("echo", "echo_reply", "hop", "hop_reply")
TRAFFIC = ("delivered", "intercepted", "forwarded", "dropped", "no_entry", "timeout")

WHY: Dict[str, str] = {
    "asked": "To send to an IP on its own network a host needs the MAC, so it asks everyone.",
    "answered": "The owner of the address answers, and the host that asked keeps the answer in its table.",
    "unanswered": "No host on this network owns that address.",
    "echo": "A ping asks a host to answer.",
    "hop": "A probe lives for a set number of hops. The machine where it runs out, or the address itself if it gets "
           "that far, answers.",
    "hop_reply": "That machine is on the way to the address, or is the address itself.",
    "echo_reply": "The host is there: it answered.",
    "sent": "Anyone on the LAN can send an ARP reply; nothing checks who sent it.",
    "accepted": "ARP has no authentication, so the host believed the reply.",
    "ignored": "A reply only updates an entry the host already has. It did not ask for this address.",
    "forwarded": "Forwarding is on, so your machine passed the frame on. Both ends notice nothing.",
    "forwarding": "Your machine decides whether traffic it intercepts reaches the host it was meant for.",
    "timeout": "No answer came back, so the host gave up.",
    "dropped": "No host owns that MAC, so the frame went nowhere.",
    "no_entry": "Without an ARP entry the sender does not know which MAC to send to.",
    **TCP_WHY,
    **PING_WHY,
}

READ_ONLY: Dict[str, str] = {
    "help": "Listed the commands you can use.",
    "ip": "You looked up your own IP and MAC address.",
    "arp-scan": "You listed the other hosts on the network.",
    "nmap": "You looked for hosts on a network.",
    "tcpdump": "You checked for traffic you have intercepted.",
    "arp": "You looked at your own ARP table.",
    "show-arp": "Teaching view: you looked inside a host's ARP table.",
    "explain": "Teaching view: the checks behind the last event.",
    "wait": "Time passed.",
}


# ----- what the player has not found out yet --------------------------------

UNKNOWN = "?"


def redact(value: Any, secrets: List[str]) -> Any:
    """``value`` with every address in ``secrets`` replaced by a question mark, however deep."""
    if not secrets:
        return value
    pattern = re.compile(r"(?<![\w.:])(?:" + "|".join(map(re.escape, secrets)) + r")(?!\w|[.:]\w)")

    def clean(v: Any) -> Any:
        if isinstance(v, str):
            return pattern.sub(UNKNOWN, v)
        if isinstance(v, dict):
            return {k: clean(x) for k, x in v.items()}
        if isinstance(v, list):
            return [clean(x) for x in v]
        return v

    return clean(value)


def undiscovered(session: Session, typed: bool = False) -> List[str]:
    """The addresses the page must not be told.

    With ``typed``, an IP the player has typed is left out: repeating it gives nothing away.
    """
    out: List[str] = []
    said = set(re.findall(r"\d+(?:\.\d+){3}", " ".join(session.history))) if typed else set()
    for h in session.network.hosts.values():
        if h.name not in session.discovered:
            out += [h.mac] if h.ip in said else [h.ip, h.mac]
    return out


# ----- snapshot ------------------------------------------------------------

def goal_json(net: Network, level: Level) -> Json:
    steps = [{"text": s.text, "met": check_goal(net, s.spec)} for s in level.goal_steps]
    return {"text": level.goal_text, "met": bool(steps) and all(s["met"] for s in steps), "steps": steps}


def _name_at(net: Network, level: Level, ip: Optional[str]) -> str:
    """The host that really owns ``ip``, for use in a sentence: "the gateway"."""
    host = net.host_by_ip(ip) if ip else None
    return level.say(host.name) if host else str(ip)


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def route(level: Level, a: str, b: str) -> List[str]:
    """The points a packet passes from ``a`` to ``b`` along the level's cables ([] if none)."""
    paths = [[a]]
    seen = {a}
    while paths:
        path = paths.pop(0)
        if path[-1] == b:
            return path
        for _, x, y in level.links:
            for here, there in ((x, y), (y, x)):
                if here == path[-1] and there not in seen:
                    seen.add(there)
                    paths.append([*path, there])
    return []


def _cables(level: Level, a: str, b: str) -> List[str]:
    """The ids of the cables between ``a`` and ``b``."""
    path = route(level, a, b)
    steps = [{x, y} for x, y in zip(path, path[1:])]
    return [link_id for link_id, x, y in level.links if {x, y} in steps]


def _last_fate(net: Network, taker: str, src_ip: str, dst_ip: str) -> str:
    """What ``taker`` did with the last frame between these addresses that it intercepted."""
    return next((f.fate for f in reversed(net.frames)
                 if f.fate and taker in f.seen_by and (f.src, f.dst) == (src_ip, dst_ip)), "")


def flow_states(net: Network, level: Level) -> List[Json]:
    """Where each of the level's flows goes now.

    ``state`` is normal, poisoned (its next frame comes to you) or intercepted (one has).
    ``fate`` is what became of the last frame of an intercepted flow: forwarded, dropped, or
    empty if that is not recorded. It stays when you switch forwarding, until the next frame.
    ``lost`` says that it does not get to its destination: you keep it, or it is the
    answer to a request that you keep. For a flow you have not captured yet, it goes by
    whether you forward now.
    A TCP connection is waiting (not tried yet), connected or refused, by its last try, and
    has the ``reason`` it was refused for.
    """
    out = []
    me = net.host(level.attacker)
    for f in level.flows():
        if f.port is not None:
            reason = net.tried.get((f.src, f.hop, f.port))
            state = "waiting" if reason is None else "refused" if reason else "connected"
            out.append({"src": f.src, "dst": f.dst, "via": f.via, "state": state, "answers": False,
                        "fate": "", "lost": False, "reason": reason or None})
            continue
        sender = net.host(f.via)
        state, fate = "normal", ""
        if sender.arp_table.get(f.hop) == me.mac:
            to = net.host(f.dst).ip
            taken = any(c.by == me.name and c.src == f.src and c.dest_ip == to for c in net.captured)
            state = "intercepted" if taken else "poisoned"
            fate = _last_fate(net, me.name, net.host(f.src).ip, to) if taken else ""
        out.append({"src": f.src, "dst": f.dst, "via": f.via, "state": state, "answers": f.answers,
                    "fate": fate, "lost": state != "normal" and (fate == "dropped" if fate else not me.forwarding)})
    kept = {(f["src"], f["dst"]) for f in out if f["lost"] and not f["answers"]}
    for f in out:
        if f["answers"] and (f["dst"], f["src"]) in kept:
            f.update(state="none", lost=True)
    return out


TCP_STATES = ("waiting", "connected", "refused")

# When flows share a cable, it shows the first of these that applies.
LINK_ORDER = ("intercepted", "poisoned", "refused", "connected", "waiting", "normal", "bypassed", "idle")


def link_states(net: Network, level: Level) -> List[Json]:
    """The state of every cable, by link id, from what the level's flows do on it.

    A diverted flow marks the cables to you. If you pass it on, it is normal traffic from
    there; if you keep it, the cables it no longer reaches are ``bypassed``. A TCP connection
    marks its cables with its own state. The label names an attack on your own cable, a
    bypassed one, and the last cable of a refused connection.
    """
    states: Dict[str, set] = {link_id: {"idle"} for link_id, _, _ in level.links}
    flows, refusing = flow_states(net, level), set()
    fates = {f["fate"] for f in flows if f["state"] == "intercepted"}
    for flow in flows:
        usual = _cables(level, flow["src"], flow["dst"])
        used: List[str] = []
        if flow["state"] in ("normal", *TCP_STATES):
            for link_id in usual:
                states[link_id].add(flow["state"])
            if flow["state"] == "refused":
                refusing.add(flow["dst"])
            continue
        if flow["state"] != "none":
            used = _cables(level, flow["src"], level.attacker)
            for link_id in used:
                states[link_id].add(flow["state"])
        if flow["lost"]:
            for link_id in set(usual) - set(used):
                states[link_id].add("bypassed")
        else:
            for link_id in _cables(level, level.attacker, flow["dst"]):
                states[link_id].add("normal")
    out = []
    for link_id, a, b in level.links:
        state = next(s for s in LINK_ORDER if s in states[link_id])
        label = None
        if state == "bypassed" or (state == "refused" and refusing & {a, b}) or (state == "poisoned" and level.attacker in (a, b)):
            label = state
        elif state == "intercepted" and level.attacker in (a, b):
            label = INTERCEPT_LABEL if fates == {"dropped"} else state
        out.append({"id": link_id, "state": state, "label": label})
    return out


def status_json(net: Network, level: Level, goal_met: bool) -> Json:
    """The line under the map, saying so if a monitor has raised an alarm."""
    status = _flow_status(net, level, goal_met)
    alarmed = next((d.alarmed for d in level.defences if d.alarmed), "")
    if alarmed and check_goal(net, {"type": "monitor_alarm_raised"}):
        text = status["text"]
        status["text"] = f"{alarmed}: {text[:1].lower()}{text[1:]}"
    return status


def _flow_status(net: Network, level: Level, goal_met: bool) -> Json:
    """What the traffic is doing. ``state`` is goal, poisoned, defended, refused or normal."""
    flows = flow_states(net, level)
    taken = [f for f in flows if f["state"] == "intercepted"]
    fooled = next((f for f in flows if f["state"] == "poisoned"), None)
    if taken:
        # Each connection is a workstation's: count those, unless it is one, there and back.
        owners = {f["dst"] if f["answers"] else f["src"] for f in taken}
        whose = f"traffic of {len(owners)} hosts" if len(owners) > 1 \
            else f"{possessive(taken[0]['src'])} traffic" if len(taken) == 1 else "both directions"
        # What was done with it, if that is known and the same for all of it.
        fates = {f["fate"] for f in taken}
        text = f"{whose} captured" + (", passed on" if fates == {"forwarded"} else ", not forwarded" if fates == {"dropped"} else "")
        return {"state": "goal", "text": f"Goal reached, {text}" if goal_met else _cap(text)}
    if fooled:
        return {"state": "poisoned", "text": f"{_cap(fooled['via'])} poisoned, its {fooled['dst']} "
                                             "traffic now comes to you"}
    tcp = [f for f in flows if f["state"] in TCP_STATES]
    # The one that was refused, if any; before anyone has tried, a defence has the word.
    shown = next((f for f in tcp if f["state"] == "refused"), tcp[0] if tcp else None)
    if shown and (goal_met or shown["state"] != "waiting" or not level.defence):
        client, server = level.say(shown["src"]), level.say(shown["dst"])
        # A won level says how it was won, whatever has happened since.
        if goal_met and check_goal(net, {"type": "connection_refused", "host": shown["src"]}):
            return {"state": "goal", "text": f"Goal reached: {server} refused {client}"}
        text = {"waiting": f"{client} has not connected to {server} yet", "refused": f"{client} was refused by {server}",
                "connected": f"{client} is connected to {server}"}[shown["state"]]
        return {"state": "goal" if goal_met else "refused" if shown["state"] == "refused" else "normal",
                "text": f"Goal reached, {text}" if goal_met else _cap(text)}
    if level.defence:
        return {"state": "defended", "text": level.defence.status}
    if flows:
        return {"state": "normal", "text": f"Normal, {flows[0]['src']} talking to {flows[0]['dst']}"}
    return {"state": "normal", "text": "Normal"}


def tcp_flows_json(net: Network, level: Level) -> Json:
    """The level's TCP connections and how each went last; no key at all without any."""
    out = [{key: f[key] for key in ("src", "dst", "state", "reason")}
           for f in flow_states(net, level) if f["state"] in TCP_STATES]
    return {"flows": out} if out else {}


def shown_ip(h: Host) -> str:
    """The address on the map: a host's own, or the range of a group."""
    return h.group.network if h.group else h.ip


def topology(net: Network, level: Level) -> Json:
    """What the map is drawn from: hosts, the points where cables meet, and cables."""
    hosts = []
    for name, (x, y) in level.layout.items():
        h = net.host(name)
        hosts.append({
            "id": name, "name": name, "role": level.roles[name], "ip": shown_ip(h),
            # A MAC only matters on the same network, so nobody here can know the others.
            "mac": h.mac if h.on_lan else None,
            "icon": level.icons.get(name, "laptop"), "x": x, "y": y,
            "show_table": name in level.show_tables,
            **({"group": {"count": h.group.count, "broadcast": h.group.broadcast}} if h.group else {}),
        })
    plan = level.plan
    return {
        "hosts": hosts,
        **({"plan": {"width": plan.width, "height": plan.height, "label": list(plan.label),
                     "cards": {name: list(at) for name, at in plan.cards.items()}}} if plan else {}),
        "junctions": [{"id": name, "x": x, "y": y} for name, (x, y) in level.junctions.items()],
        "links": [{"id": link_id, "a": a, "b": b} for link_id, a, b in level.links],
    }


def frames_json(net: Network, player: str) -> List[Json]:
    """Every frame the player's network card saw, oldest first, numbered from 1.

    That is broadcasts, frames delivered to it (also those meant for someone else) and
    frames it sent. A frame passed on is listed once, with what happened to it. The packets
    of a flood that differ in nothing but their source are listed once, where the first was.
    """
    rows: Dict[Any, List[Frame]] = {}
    for at, f in enumerate(net.frames):
        if player in f.seen_by:
            rows.setdefault(at if f.batch is None else (f.batch, f.dst, f.payload, f.segment), []).append(f)
    return [{"n": n, "src": f.src, "dst": f.dst, "type": f.kind, "payload": f.payload,
             "broadcast": f.dst == BROADCAST, "encrypted": f.encrypted, "fate": f.fate or None,
             **segment_json(same)}
            for n, same in enumerate(rows.values(), start=1) for f in same[:1]]


def segment_json(same: List[Frame]) -> Json:
    """What a TCP frame has beside the rest, and nothing but the counts for any other.

    ``count`` is there for more than one packet, and ``sources`` if they claim different ones.
    """
    s = same[0].segment
    sources = len({f.src for f in same})
    return {**({"port": s.port, "flags": s.flags, "seq": s.seq, "ack": s.ack, "data": s.data or None} if s else {}),
            **({"count": len(same)} if len(same) > 1 else {}), **({"sources": sources} if sources > 1 else {})}


def monitor_json(net: Network) -> Optional[Json]:
    """The address monitor's records, by address, and its alarms, newest last; None without one."""
    m = net.monitor
    if m is None:
        return None
    return {"records": [{"ip": ip, "mac": m.records[ip]} for ip in sorted(m.records, key=ip_key)],
            "alarms": [{"n": a.index, "kind": a.kind, "ip": a.ip, "old_mac": a.old_mac, "new_mac": a.new_mac}
                       for a in m.alarms]}


def uses(spec: Mapping[str, Any], kind: str) -> bool:
    """True if a goal spec is of this type, or has one that is among its parts."""
    return spec["type"] == kind or any(uses(g, kind) for g in spec.get("goals", ()))


def captured_json(session: Session, level: Level) -> Json:
    """How many packets you have captured; no key at all on a TCP level where that is no part of the goal."""
    if level.show_tcp and not any(uses(s.spec, "traffic_captured") for s in level.goal_steps):
        return {}
    return {"captured_count": sum(1 for c in session.network.captured if c.by == session.attacker)}


def tcp_json(net: Network, level: Level) -> Json:
    """The half-open connections of the servers the level shows; no key at all without any.

    Nothing here has a sequence number, nor says how a server picks them.
    """
    def blocklist(stack: TcpStack) -> Json:
        return {} if stack.source_limit is None else {"limit": stack.source_limit, "blocked": list(stack.blocked)}

    shown = [{"name": h.name, "queue_size": h.tcp.queue_size, "lifetime": h.tcp.lifetime,
              "half_open": [{"ip": e.client_ip, "port": e.port, "age": e.age} for e in h.tcp.half_open],
              "connections": len(h.tcp.connections), **blocklist(h.tcp), **({"cookies": True} if h.tcp.cookies else {})}
             for h in net.hosts.values() if h.name in level.show_tcp and h.tcp is not None]
    return {"tcp": shown} if shown else {}


def limits_json(net: Network) -> Json:
    """The limited links and what they have carried in this tick; no key at all without any.

    ``lost`` is how many packets found the link full.
    """
    out = []
    for h in net.hosts.values():
        for way, limit, count in (("out", h.uplink, h.sent), ("in", h.downlink, h.arrived)):
            if limit is not None:
                out.append({"name": h.name, "way": way, "limit": limit, "used": min(count, limit), "lost": max(count - limit, 0)})
    return {"limits": out} if out else {}


def commands_json(level: Level) -> List[Json]:
    """The commands of the level, in its order, for the command list."""
    return [{"name": name, "template": COMMANDS[name].usage_without(level.hidden_flags), "help": COMMANDS[name].help_text}
            for name in level.allowed]


def summary_json(level: Level, bonus: Optional[bool] = None) -> Optional[Json]:
    s = level.summary
    if s is None:
        return None
    rows = [("Attack", s.attack), *s.extra, ("Defence", s.defence), ("Weakness type", s.weakness),
            ("Cost", s.cost), ("In practice", s.practice), *([("Also in practice", s.also)] if s.also else [])]
    if level.bonus and bonus is not None:
        rows.append((level.bonus.label, level.bonus.yes if bonus else level.bonus.no))
    return {"rows": [{"label": label, "text": text} for label, text in rows], "next": s.next}


def defence_json(d: Optional[Defence]) -> Optional[Json]:
    return {"name": d.name, "line": d.line, "label": d.label} if d else None


def extras_json(level: Level) -> Json:
    """What only some levels have: left out, not empty, on the others."""
    out: Json = {}
    if level.more_defences:
        out["more_defences"] = [defence_json(d) for d in level.more_defences]
    if level.find_tip:
        out["find_tip"] = level.find_tip
    return out


def snapshot(session: Session, level: Level, prev: Optional[Network] = None) -> Json:
    """Everything the map draws. Rows that differ from ``prev`` are marked ``changed``.

    The addresses of hosts the player has not discovered are left out, everywhere.
    """
    net = session.network
    goal = goal_json(net, level)
    hosts = []
    for name in level.layout:
        h = net.host(name)
        before = prev.host(name) if prev is not None else None
        rows = []
        for ip in sorted(h.arp_table, key=ip_key):
            mac = h.arp_table[ip]
            owner, real = net.host_by_mac(mac), net.host_by_ip(ip)
            rows.append({
                "ip": ip,
                "mac": mac,
                "owner": owner.name if owner else None,
                "wrong": bool(real) and real is not owner,
                "locked": h.static_entries.get(ip) == mac,
                "changed": before is not None and before.arp_table.get(ip) != mac,
            })
        hosts.append({
            "name": name, "role": level.roles[name], "ip": shown_ip(h), "mac": h.mac if h.on_lan else None,
            "arp": rows, "known": name in session.discovered,
        })
    snap = redact({
        "level": {
            "id": level.id, "title": level.title, "briefing": level.briefing or None,
            "goal_text": level.goal_text, "commands": commands_json(level),
            # Only how many: the text is sent one hint at a time, when asked for.
            "hint_counts": [len(s.hints) for s in level.goal_steps],
            "has_example": bool(level.walkthrough),
            "intro": {"text": level.intro.text, "scene": list(level.intro.scene)},
            "tour_notes": dict(level.tour_notes),
            "defence": defence_json(level.defence),
            **extras_json(level),
        },
        "topology": topology(net, level),
        "player": level.attacker,
        "hosts": hosts,
        "monitor": monitor_json(net),
        "links": link_states(net, level),
        "forwarding": net.host(level.attacker).forwarding,
        **captured_json(session, level),
        "goal": goal,
        # Only once the level is won: it says how.
        "summary": summary_json(level, session.bonus) if goal["met"] else None,
        "status": status_json(net, level, goal["met"]),
        "teaching_view": True,
        "clock": net.clock,
        **tcp_json(net, level),
        **tcp_flows_json(net, level),
        **limits_json(net),
    }, undiscovered(session))
    # A frame or an alarm may repeat an address the player typed; the map does not show it for that.
    if snap["monitor"]:
        snap["monitor"]["alarms"] = redact(monitor_json(net)["alarms"], undiscovered(session, typed=True))
    snap["frames"] = redact(frames_json(net, session.attacker), undiscovered(session, typed=True))
    return snap


def arp_changes(before: Network, after: Network) -> List[Json]:
    """Every ARP entry that was added or changed, host by host."""
    out = []
    for name, h in after.hosts.items():
        old = before.host(name)
        old_table = old.arp_table if old else {}
        for ip in sorted(h.arp_table, key=ip_key):
            if old_table.get(ip) != h.arp_table[ip]:
                out.append({"host": name, "ip": ip, "from": old_table.get(ip), "to": h.arp_table[ip]})
    return out


# ----- events and animations ----------------------------------------------

def defence_with(level: Level, mechanism: Callable[[Edit], bool], words: Callable[[Defence], Any]) -> Optional[Defence]:
    """The level's defence that is turned on by an edit ``mechanism`` accepts.

    One that does not say how it is turned on is told by its ``words``.
    """
    return next((d for d in level.defences if (any(map(mechanism, d.on)) if d.on else words(d))), None)


def sets_tcp(host: Optional[str], field: str) -> Callable[[Edit], bool]:
    """Whether an edit is of this setting, on this host (None: on any)."""
    return lambda e: isinstance(e, SetTcp) and e.field == field and host in (None, e.host)


def defence_behind(event: Event, level: Level) -> Optional[Defence]:
    """The defence that decided ``event``: the one that refused a forged reply, raised an
    alarm, blocked an address, answered without keeping a record or kept you from reading what you captured. None if no defence did."""
    if event.kind == "rejected":
        return defence_with(level, lambda e: isinstance(e, LockEntry) and e.host == event.host, lambda d: d.rejected)
    if event.kind in BLOCKS:
        return defence_with(level, sets_tcp(event.host, "source_limit"), lambda d: d.rejected)
    if event.kind in COOKIES:
        return defence_with(level, sets_tcp(event.host, "cookies"), lambda d: d.rejected)
    if event.kind == "alarm":
        return defence_with(level, lambda e: isinstance(e, SetMonitor), lambda d: d.alarmed)
    if event.kind == "intercepted" and event.encrypted:
        return defence_with(level, lambda e: isinstance(e, SetEncryption), lambda d: d.label == PROTECT)
    return None


def decided_by(event: Event, level: Level) -> str:
    """Whose ARP table decided where a frame went: its sender's, or the gateway's on the way back.

    The event's own host is where the frame ended up, so the level's flows say whose it was.
    """
    to = level.scenario().host_by_ip(event.ip)
    via = next((f.via for f in level.flows() if (f.src, f.dst) == (event.src, to.name if to else None)), event.src)
    if via == event.src:
        return f"{_cap(level.say(via))} is the sender, and its ARP table decided where it went."
    return f"{_cap(level.whose(via))} ARP table decided where it went."


def event_json(event: Event, level: Level) -> Json:
    why = decided_by(event, level) if event.kind in ("delivered", "intercepted") else WHY.get(event.kind, "")
    defence = defence_behind(event, level)
    if defence:
        why = f"{why} {defence.why}" if event.kind == "intercepted" else defence.why
    return {
        "kind": event.kind,
        "text": event.text,
        "why": why,
        "host": event.host,
        "src": event.src,
        "dst": event.dst,
        "ip": event.ip,
        "trace": [{"check": s.check, "result": s.result} for s in event.trace],
    }


def tcp_packet(events: Tuple[Event, ...], at: int) -> Optional[Tuple[str, str, bool]]:
    """The packet event ``at`` stands for, as (flags, outcome, whether it goes back), if any.

    ``outcome`` is syn, half_open, cookie (answered, nothing kept), dropped, blocked,
    lost (the link was full), connected or refused. A flood is one packet
    with a count: blocked if the server dropped any of it for its address, otherwise half_open
    if it kept a place for any. Lost, if any of it was, comes before all of these.
    """
    e = events[at]
    beside = {x.kind for x in events[max(at - 1, 0):at + 2]}
    if e.kind == "syn":
        if beside & set(BLOCKS):
            return "SYN", "blocked", False
        if "link_full" in beside:
            return "SYN", "lost", False
        return "SYN", "dropped" if "syn_dropped" in beside else "syn", False
    if e.kind == "connect_failed":  # a full server says nothing
        return None if beside & {"syn_dropped", "link_full", *BLOCKS} else ("RST", "refused", True)
    if e.lost:
        return "SYN", "lost", False
    if e.kind == "syn_sent":
        return "SYN", "blocked" if e.barred else "half_open" if e.kept else "dropped", False
    return {"half_open": ("SYN/ACK", "half_open", False), "cookie": ("SYN/ACK", "cookie", False), "syn_cookies": ("SYN", "cookie", False), "connected": ("ACK", "connected", False),
            "syn_closed": ("SYN", "refused", False), "ack_opened": ("ACK", "connected", False),
            "ack_ignored": ("ACK", "dropped", False), "ack_lost": ("ACK", "lost", False), "ack_blocked": ("ACK", "blocked", False)}.get(e.kind)


def tcp_animation(events: Tuple[Event, ...], at: int, level: Level) -> List[Json]:
    """The moving packet of event ``at``, however many it stands for; [] if it has none."""
    e, packet = events[at], tcp_packet(events, at)
    if packet is None:
        return []
    flags, outcome, back = packet
    a, b = (e.dst, e.src) if back else (e.src, e.dst)
    return [{"from": a, "to": b, "kind": "tcp", "outcome": outcome, "count": e.count,
             "label": flags if e.count == 1 else f"{flags} x{e.count}", "path": route(level, a, b)}]


def ping_animation(e: Event, level: Level) -> List[Json]:
    """The pings of a ``send-ping``, or the answers to them, as one moving packet."""
    label = "echo reply" if e.kind == "ping_replies" else "echo request"
    outcome = "lost" if e.lost else "echo_reply" if e.kind == "ping_replies" else "echo"
    return [{"from": e.src, "to": e.dst, "kind": "echo", "outcome": outcome, "count": e.count,
             "label": label if e.count == 1 else f"{label} x{e.count}", "path": route(level, e.src, e.dst)}]


def animations_for(events: Tuple[Event, ...], level: Level, lan: Tuple[Host, ...] = ()) -> List[Json]:
    """The packets to move on the map: one per ARP verdict or arrival, from the events.

    Traffic you intercept is ``intercepted``, or ``kept`` if you do not pass it on.
    ``lan`` are the hosts a broadcast reaches. ``path`` is every point the packet passes, hosts and junctions, ends included.
    """
    out = []
    passed_on = any(e.kind == "forwarded" for e in events)
    for at, e in enumerate(events):
        if e.kind == "asked":
            # A broadcast: one packet to every other host on the LAN, all at the same time.
            out += [{"from": e.src, "to": h.name, "kind": "arp", "outcome": "asked",
                     "label": f"who has {e.ip}?", "path": route(level, e.src, h.name), "together": True}
                    for h in lan if h.name != e.src]
            continue
        if e.src is None or e.dst is None:
            continue
        if e.kind in TCP_WHY:
            out += tcp_animation(events, at, level)
            continue
        if e.kind in PING_WHY:
            out += ping_animation(e, level)
            continue
        if e.kind in ARP_VERDICTS or e.kind == "answered":
            kind, label = "arp", f"{e.ip} is at {e.mac}"
        elif e.kind in ECHOES:
            kind, label = "echo", e.payload
        elif e.kind in TRAFFIC:
            kind, label = "traffic", "encrypted" if e.encrypted else e.payload
        else:
            continue
        outcome = "kept" if e.kind == "intercepted" and not passed_on else e.kind
        out.append({"from": e.src, "to": e.dst, "kind": kind, "outcome": outcome, "label": label,
                    "path": route(level, e.src, e.dst)})
    return out


def new_events(before: Session, after: Session) -> Tuple[Event, ...]:
    """The events the last command caused; () if it caused none (``last_events`` is kept)."""
    return after.last_events if after.last_events is not before.last_events else ()


# ----- feedback ------------------------------------------------------------

def _fb(level: str, message: str, hint: Optional[str] = None, changed: bool = False) -> Json:
    return {"level": level, "message": message, "hint": hint, "changed": changed}


def _tip(level: Level, command: str, text: str) -> str:
    """``text``, if the level has the command it recommends; otherwise nothing."""
    return text if command in level.allowed else ""


def error_feedback(status: str, name: str, output: List[str], net: Network, level: Level) -> Json:
    """Feedback for a line the shell refused. Nothing changes on the network."""
    first = output[0] if output else ""
    if status == "empty":
        return _fb("info", "Type a command. Try help.")
    if status == "parse":
        return _fb("error", "Could not read that line. Check your quotes.", NOTHING_CHANGED)
    if status in ("unknown", "not_allowed"):
        return _fb("error", first, NOTHING_CHANGED)
    if status == "usage":
        return _fb("error", f"{name} is written like this: {COMMANDS[name].usage_without(level.hidden_flags)}", NOTHING_CHANGED)
    if first.startswith("invalid mac"):
        hint = "A MAC is six pairs of hex digits, like aa:bb:cc:dd:ee:ff." \
            + _tip(level, "ip", " ip addr shows yours.")
    elif first.startswith("no host with address"):
        hint = _tip(level, "arp-scan", "arp-scan -l lists the hosts on this network.") or None
    elif first.startswith("no host named"):
        hint = f"Host names on this network: {', '.join(net.hosts)}."
    else:
        hint = None
    return _fb("error", first or "That did not work.", hint)


def arp_feedback(new: Session, level: Level, verdict: Event, changes: List[Json]) -> Json:
    """What a forged reply did, from the target's verdict on it."""
    net = new.network
    who, ip, mac = verdict.host, verdict.ip, verdict.mac
    if verdict.kind == "rejected":
        defence = defence_behind(verdict, level)
        text = defence.rejected if defence else "The {host} refused your reply about {ip}."
        return _fb("warn", text.format(host=who, ip=ip), NOTHING_CHANGED)
    the_host = level.say(who)
    if verdict.kind == "ignored":
        return _fb("warn", f"{_cap(the_host)} has no entry for {ip} and did not ask for one, so it ignored your reply.",
                   f"{ip} is not on this network, so {the_host} never looks up its MAC. " + NOTHING_CHANGED
                   if (owner := net.host_by_ip(ip)) and not owner.on_lan else NOTHING_CHANGED)
    if not changes:
        return _fb("info", f"{_cap(the_host)} accepted the reply, but it already had that entry.",
                   NOTHING_CHANGED)
    owner = net.host_by_mac(mac)
    if owner is None:
        return _fb("warn", f"{_cap(the_host)} now thinks {ip} is at {mac}, a MAC nobody owns.",
                   "Its traffic for that IP will be dropped."
                   + _tip(level, "ip", " ip addr shows your own MAC."), True)
    if owner.name != new.attacker:
        return _fb("warn", f"{_cap(the_host)} now thinks {ip} is at {possessive(owner.name)} MAC.",
                   "That MAC is not yours, so the traffic will not come to you."
                   + _tip(level, "ip", " Check ip addr."), True)

    flows = level.flows()
    claimed, claimed_host = _name_at(net, level, ip), net.host_by_ip(ip)
    claimed_name = claimed_host.name if claimed_host else ""
    mine = next((f for f in flows if (f.via, f.hop) == (who, ip)), None)
    if (mine or not flows) and (who, claimed_name) not in level.wrong_replies:
        if mine and mine.answers:
            shared = len({f.dst for f in flows if f.answers}) > 1  # one host's turn on each wait
            turn = "Each `wait` is the next workstation's turn." if shared else f"`wait` lets {level.say(mine.dst)} send something."
            return _fb("success", f"{_cap(the_host)} now believes {claimed} is at your MAC.",
                       f"Replies meant for {level.say(mine.dst)} will now come to you." + _tip(level, "wait", f" {turn}"), True)
        carries = _cap(level.whose(mine.src)) if mine else "Its"
        return _fb("success", f"{_cap(the_host)} now believes {claimed} is at your MAC.",
                   f"{carries} next {level.traffic.get(mine.src if mine else who, 'traffic')} will come to you."
                   + _tip(level, "wait", " Try wait."), True)
    if (who, claimed_name) in level.wrong_replies:
        return _fb("warn", level.wrong_replies[who, claimed_name], changed=True)
    # The reply worked, but not on an entry this level is about.
    wanted = next((f for f in flows if f.via == who), None)
    if wanted is not None:
        real = _name_at(net, level, wanted.hop)
        return _fb("warn", f"{_cap(the_host)} now sends traffic for {ip} to you.",
                   f"{_cap(level.whose(who))} {level.traffic.get(who, 'traffic')} goes to {real}, "
                   f"so claim {possessive(real)} IP.", True)
    want = flows[0]
    return _fb("warn", f"You poisoned {level.whose(who)} ARP table.",
               f"The goal is {level.whose(want.src)} traffic to {level.say(want.dst)}, so poison {level.say(want.via)}.", True)


def traffic_feedback(new: Session, level: Level, events: Tuple[Event, ...]) -> Json:
    """Where scheduled traffic ended up, there and back."""
    def what(e: Event) -> str:
        # Without the key you cannot tell what it is, only whose it is.
        kind = "traffic" if e.encrypted else level.traffic.get(e.src, "traffic")
        return f"{level.whose(e.src)} {kind}"

    mine = [e for e in events if e.kind == "intercepted" and e.dst == new.attacker]
    failed = next((e for e in events if e.kind == "timeout"), None)
    if mine:
        taken = " and ".join(what(e) for e in mine)
        them = "it" if len(mine) == 1 else "them"
        unread = ""
        if any(e.encrypted for e in mine):
            unread = " It is encrypted, so you cannot read it." if len(mine) == 1 \
                else " They are encrypted, so you cannot read them."
        if new.network.host(new.attacker).forwarding:
            pointer = next((d.unread for d in (defence_behind(e, level) for e in mine) if d and d.unread), "")
            if pointer:
                return _fb("success", f"You captured {taken} and passed {them} on.{unread}", pointer, True)
            missed = next((e for e in events if e.kind == "delivered"), None)
            return _fb("success", f"You captured {taken} and passed {them} on.{unread}",
                       _cap(f"{what(missed)} went past you, to {level.say(missed.dst)}.") if missed
                       else "Nobody noticed anything this time.", True)
        return _fb("success", f"You captured {taken} and did not pass {them} on.{unread}",
                   f"{_cap(level.whose(failed.src))} connection timed out." if failed
                   else f"It never reached {level.say(mine[0].hop)}.", True)
    event = next((e for e in events if e.kind in TRAFFIC), events[-1])
    if event.kind == "intercepted":
        return _fb("warn", f"{_cap(what(event))} went to {level.say(event.dst)}, not to you or {level.say(event.hop)}.",
                   _tip(level, "ip", "Use your own MAC from ip addr. ") + NOTHING_CHANGED)
    if event.kind == "delivered":
        redirected = any(f["state"] != "normal" for f in flow_states(new.network, level))
        text = level.not_redirected if redirected else level.nothing_poisoned
        if text:
            return _fb("info", text.format(whose=_cap(level.whose(event.src))), NOTHING_CHANGED)
        return _fb("info", f"{_cap(level.whose(event.src))} traffic went to the real {event.hop}. You captured nothing. "
                           "Redirect it first.", NOTHING_CHANGED)
    if event.kind == "dropped":
        return _fb("warn", f"{_cap(what(event))} went to a MAC nobody owns and was dropped.",
                   _tip(level, "ip", "Use your own MAC from ip addr. ") + NOTHING_CHANGED)
    return _fb("warn", f"{_cap(level.say(event.src))} found no host at {event.ip}, so nothing was sent.", NOTHING_CHANGED)


def echo_feedback(events: Tuple[Event, ...]) -> Json:
    """A ping or a traceroute that was answered."""
    event = events[-1]
    if event.kind == "hop_reply":
        hops = [e.ip for e in events if e.kind == "hop_reply"]
        if len(hops) == 1:
            return _fb("info", f"{event.ip} is one hop away: it is on your own network.")
        return _fb("info", f"Your traffic to {event.ip} goes through {hops[0]} first.",
                   f"{hops[0]} is this network's router, also called its gateway.")
    return _fb("info", f"{event.ip} answered your ping.",
               "Your machine now knows the MAC it needs to reach it.")


NEW_TICK = "The next `wait` ends this tick, and every link is empty again."
HALF_OPEN_HINT = "A half-open entry is dropped after a few ticks if the ACK never arrives."


def _count(n: int, what: str) -> str:
    return f"{n} {what}{'' if n == 1 else 's'}"


def blocklist(level: Level, host: Optional[str]) -> Optional[Defence]:
    """The defence that keeps the blocklist of the server ``host``, if it has one."""
    return defence_with(level, sets_tcp(host, "source_limit"), lambda d: d.label == PREVENT and level.show_tcp)


def blocked_says(level: Level, host: str, whose: str) -> str:
    """In the defence's words, that ``host`` has blocked ``whose`` address."""
    defence = blocklist(level, host)
    text = defence.rejected if defence else "{host} has blocked {ip}."
    return text.format(host=level.say(host), ip=whose)


def barred_feedback(event: Event, level: Level, new: bool) -> Json:
    """What came of SYNs a server dropped for their address, which it had blocked or blocks now."""
    n, kept = event.count, event.kept
    text = _cap(blocked_says(level, event.host, event.source or "your address"))
    if kept:
        text += f" It kept {_count(kept, 'half-open connection')} and dropped {_count(event.barred, 'SYN')} because of the block."
    else:
        text += f" It dropped {'the SYN' if n == 1 else f'all {n} SYNs'} because of the block."
    if event.source and kept:
        text += f" Its {'reply' if kept == 1 else 'replies'} went to the claimed address, not to you."
    return _fb("info" if event.source else "warn", text, HALF_OPEN_HINT if kept else None if new else NOTHING_CHANGED, bool(kept) or new)


def cookie_feedback(event: Event, level: Level) -> Json:
    """What came of SYNs that a server answered without keeping anything."""
    defence = defence_behind(event, level)
    text = _cap((defence.rejected if defence else "{host} answered without keeping a record.").format(
        host=level.say(event.host), ip=event.source or "your address"))
    return _fb("warn", text, NOTHING_CHANGED)


def syn_feedback(event: Event, level: Level, new_block: bool = False) -> Json:
    """What came of the SYNs of one ``send-syn``; ``new_block`` if it got an address blocked."""
    if event.barred:
        return barred_feedback(event, level, new_block)
    if event.kind == "syn_lost":
        what = "the SYN was" if event.count == 1 else f"all {event.count} SYNs were"
        return _fb("warn", f"{_cap(level.whose(event.dst))} link is full, so {what} lost.", NOTHING_CHANGED)
    if event.kind == "syn_cookies":
        return cookie_feedback(event, level)
    if event.kind == "syn_no_host":
        return _fb("warn", f"No host answers at {event.ip}.", NOTHING_CHANGED)
    server, n, kept = level.say(event.dst), event.count - event.lost, event.kept
    if event.kind == "syn_closed":
        text = f"Nothing listens on that port. {_cap(server)} sent {'a reset' if n == 1 else f'{n} resets'}."
    elif not kept:
        what = "the SYN" if n == 1 else f"all {n} SYNs"
        return _fb("warn", f"{_cap(server)} had no room for another half-open connection and dropped {what}.",
                   NOTHING_CHANGED)
    else:
        full = " because its queue was full" if blocklist(level, event.dst) else ""
        did = f"kept {_count(kept, 'half-open connection')} and dropped {n - kept}{full}" if kept < n \
            else f"kept {'' if n == 1 else 'all '}{_count(n, 'half-open connection')}"
        text = f"{_cap(server)} {did}. It is waiting for " \
            + ("an ACK that has not come." if kept == 1 else "ACKs that have not come.")
    if event.source:
        replies = n if event.kind == "syn_closed" else kept
        to = "the claimed addresses" if event.source == RANDOM_SOURCE and replies > 1 else "the claimed address"
        text += f" {_cap(level.whose(event.dst))} {'reply' if replies == 1 else 'replies'} went to {to}, not to you."
    if not kept:
        return _fb("warn", text, NOTHING_CHANGED)
    return _fb("success", text, HALF_OPEN_HINT + _tip(level, "wait", " `wait` lets a tick pass."), True)


def connect_feedback(events: Tuple[Event, ...], level: Level, player: str) -> Json:
    """A connection someone tried to open, and what a server gave up on."""
    said, kinds = [], {e.kind for e in events}
    end = next((e for e in events if e.kind in ("connected", "connect_failed")), None)
    mine = end is not None and end.src == player
    if end is not None and end.kind == "connected":
        server = level.say(end.dst)
        said.append(f"You are connected to {server} on port {end.port}. The packet panel shows the three packets: SYN, SYN/ACK, ACK."
                    if mine else f"{_cap(level.say(end.src))} connected to {server}.")
    elif end is not None:
        if "syn_dropped" in kinds:
            why = f"{level.say(end.dst)} had no room for another half-open connection, so it did not answer."
        elif "link_full" in kinds:
            why = f"{level.whose(end.dst)} link was full, so {'your' if mine else 'its'} SYN was lost."
        elif kinds & {"blocked", "syn_blocked"}:
            why = blocked_says(level, end.dst, "your address" if mine else "its address")
        elif end.dst is None:
            why = f"no host answers at {end.ip}."
        else:
            why = f"nothing listens on that port. {_cap(level.say(end.dst))} sent a reset."
        said.append(_cap(why) if mine else f"{_cap(level.say(end.src))} was refused: {why}")
    said += [f"{_cap(level.say(e.host))} gave up on {_count(e.count, 'half-open connection')}."
             for e in events if e.kind == "expired"]
    changed = bool(kinds & {"connected", "expired", "blocked"})
    if mine:
        return _fb("success" if "connected" in kinds else "warn", " ".join(said), None if changed else NOTHING_CHANGED, changed)
    return _fb("info", " ".join(said), changed=changed)


def ack_feedback(event: Event, level: Level) -> Json:
    """What a server made of the ACK of a ``send-ack``. It never says which part was wrong."""
    if event.kind == "ack_no_host":
        return _fb("warn", f"No host answers at {event.ip}.", NOTHING_CHANGED)
    if event.kind == "ack_lost":
        return _fb("warn", f"{_cap(level.whose(event.dst))} link is full, so the ACK was lost.", NOTHING_CHANGED)
    server = _cap(level.say(event.dst))
    if event.kind == "ack_blocked":
        return _fb("warn", _cap(blocked_says(level, event.host, event.source or "your address")), NOTHING_CHANGED)
    if event.kind == "ack_ignored":
        return _fb("warn", f"{server} ignored it. It was not waiting for that address, or did not expect "
                           "that number.", NOTHING_CHANGED)
    return _fb("success", f"{server} was waiting for that address, and the number matched. The connection is open.",
               changed=True)


def with_links(feedback: Json, event: Event, net: Network, level: Level, what: str = "SYN", to: Optional[str] = None) -> Json:
    """The feedback on a command, with what its packets did on the limited links they passed.

    ``to`` is the host they ended up at, if that is not where they were sent.
    """
    me = net.host(event.src)
    said, target = [feedback["message"]], net.host(to or event.dst) if to or event.dst else None
    if event.asked is not None:
        said.insert(0, f"{event.count} of {event.asked} {what}s left your machine: your link carries {carries(me.uplink)}.")
    if target is not None and target.downlink is not None and target.arrived:
        over = target.arrived - target.downlink
        said.append(f"{_cap(level.whose(target.name))} link carried {min(target.arrived, target.downlink)} of {target.downlink} packets this tick"
                    + (f" and lost {over}." if over > 0 else "."))
    elif me is None or me.uplink is None:
        return feedback
    # The links did change, whatever else did not.
    hint = NEW_TICK if feedback["hint"] == NOTHING_CHANGED else feedback["hint"]
    return {**feedback, "message": " ".join(said), "hint": hint, "changed": True}


def unsent_feedback(event: Event, net: Network) -> Json:
    """That nothing was sent, because your own link was used up."""
    return _fb("warn", f"Nothing was sent. Your link carries {carries(net.host(event.src).uplink)}, and it has carried them.", NEW_TICK)


def ping_feedback(events: Tuple[Event, ...], level: Level, net: Network) -> Json:
    """Who answered the pings of one ``send-ping``, and where the answers went. Facts only."""
    ping, last = events[0], events[-1]
    if last.kind == "ping_no_host":
        return with_links(_fb("warn", f"No host answers at {ping.ip}.", NOTHING_CHANGED), ping, net, level, "ping")
    if last.kind == "ping_lost":
        what = "the ping was" if ping.count == 1 else f"all {ping.count} pings were"
        return with_links(_fb("warn", f"{_cap(level.whose(ping.dst))} link is full, so {what} lost.", NOTHING_CHANGED), ping, net, level, "ping")
    many, n = last.hosts > 1, last.count
    text = f"All {last.hosts} hosts replied" if many else "One host replied"
    if last.source is None:
        flow = next(iter(level.flows()), None)
        text += ", to you" + (f", not to {level.say(flow.dst)}" if flow else "")
        text += f": the {'ping' if ping.count == 1 else 'pings'} had your own address as the source."
    else:
        whose = "Their" if many else "Its"
        if last.dst:
            to = f"{level.say(last.dst)}, the claimed source"
        else:
            to = "the claimed addresses" if last.source == RANDOM_SOURCE and ping.count > 1 else "the claimed address"
        text += f". {whose} {'reply' if n == 1 else f'{n} replies'} went to {to}, not to you."
    return with_links(_fb("success" if last.lost else "info", text, NOTHING_CHANGED), ping, net, level, "ping",
                      last.dst if last.dst and net.host(last.dst).downlink is not None else None)


def tcp_feedback(events: Tuple[Event, ...], level: Level, player: str, net: Network) -> Json:
    """What happened over TCP, in words. Facts only: no advice, and no sequence number."""
    last = events[-1]
    if last.kind == "unsent":
        return unsent_feedback(last, net)
    if last.kind.startswith("syn_") and last.kind != "syn_dropped":
        return with_links(syn_feedback(last, level, any(e.kind == "blocked" for e in events)), last, net, level)
    if last.kind.startswith("ack_"):
        return ack_feedback(last, level)
    return connect_feedback(events, level, player)


# ----- the worked example ---------------------------------------------------

def build_frames(level: Level, lines: Iterable[str],
                 session: Optional[Session] = None) -> Tuple[Session, Json, List[Json]]:
    """Run ``lines`` on a fresh copy of the level, or from ``session``, one frame per line.

    It has nothing to do with the live game. Returns the final session, the
    starting snapshot and the frames.
    """
    session = session or level.new_session()
    start = snapshot(session, level)
    frames = []
    for line in lines:
        session, response = run_line(level, session, line)
        frames.append({"line": line, **response})
    return session, start, frames


def build_example(level: Level) -> Json:
    """The worked example: the level's walkthrough on a copy of its own, with captions."""
    steps = level.walkthrough
    session, start, frames = build_frames(level, [s.line for s in steps])
    frames = [
        {**f, "caption": s.caption, "result": s.result, "title": s.title,
         "notes": [{"part": part, "meaning": meaning} for part, meaning in s.notes],
         "packet_label": s.packet_label, "spot": list(s.spot)}
        for f, s in zip(frames, steps)
    ]
    met = goal_json(session.network, level)["met"]
    return {
        "lines": [s.line for s in steps],
        "start": start,
        "frames": frames,
        "goal_met": met,
        "summary": "That is the whole attack. Now reset and try it yourself." if met
        else "The worked example did not reach the goal.",
    }


# ----- one command, end to end ---------------------------------------------

def run_line(level: Level, session: Session, line: str) -> Tuple[Session, Json]:
    """Run one line and build the full response for the browser."""
    new, output, status = session.step_with_status(line)
    try:
        words = shlex.split(line)
    except ValueError:
        words = []
    name = words[0] if words else ""
    output = [o for o in output if o != EXIT_MARKER]
    changes = arp_changes(session.network, new.network)
    # The bonus is settled once, at the moment the level is completed.
    if level.bonus and new.bonus is None and goal_json(new.network, level)["met"]:
        new = replace(new, bonus=check_goal(new.network, level.bonus.spec))

    events = new_events(session, new)
    # A monitor's alarm is a report beside what happened: the feedback is about the rest.
    acted = tuple(e for e in events if e.kind != "alarm")
    last = acted[-1] if acted else None
    if status != STATUS_OK:
        feedback = error_feedback(status, name, output, new.network, level)
    elif last and last.kind in ARP_VERDICTS:
        feedback = arp_feedback(new, level, last, changes)
    elif last and last.kind in TRAFFIC:
        feedback = traffic_feedback(new, level, acted)
    elif last and last.kind in ECHOES:
        feedback = echo_feedback(acted)
    elif acted and acted[0].kind in PING_WHY:
        feedback = ping_feedback(acted, level, new.network)
    elif last and last.kind in TCP_WHY:
        feedback = tcp_feedback(acted, level, new.attacker, new.network)
    elif last and last.kind == "forwarding":
        feedback = _fb("info", output[0], changed=True)
    elif name == "exit":
        feedback = _fb("info", "There is no exit here. Use Reset to start again.", NOTHING_CHANGED)
    elif name == "explain" and not new.last_events:
        feedback = _fb("info", "Teaching view: there is no event to explain yet.", NOTHING_CHANGED)
    else:
        feedback = _fb("info", READ_ONLY.get(name, f"Ran {name}."), NOTHING_CHANGED)

    before_goal = goal_json(session.network, level)["met"]
    snap = snapshot(new, level, prev=session.network)
    if snap["goal"]["met"] and not before_goal:
        feedback = {**feedback, "level": "success",
                    "message": feedback["message"] + " Goal complete!"}
    return new, {
        **redact({
            "status": status,
            "output": output,
            "events": [event_json(e, level) for e in events],
            "feedback": feedback,
            "changes": changes,
            "animations": animations_for(events, level, new.network.lan()),
        }, undiscovered(new, typed=True)),
        "snapshot": snap,
    }

