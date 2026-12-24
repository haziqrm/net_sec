"""Turns shell sessions into JSON for the browser: snapshot, changes, animations, feedback.

Everything here is pure, and works for any level: who sent what to whom comes from the
engine's events, and who matters from the level's data (``Level.flows``). Nothing here
looks at the arguments of a command.
"""

from __future__ import annotations

import re
import shlex
from typing import Any, Dict, List, Optional, Tuple

from playground.engine.actions import SetStaticEntry
from playground.engine.events import Event
from playground.engine.goals import check_goal
from playground.engine.state import BROADCAST, Host, Network
from playground.levels.level import Level
from playground.shell.commands.arp import ip_key
from playground.shell.registry import EXIT_MARKER
from playground.shell.session import STATUS_OK, Session

Json = Dict[str, Any]

NOTHING_CHANGED = "Nothing changed on the network."
INTERCEPT_LABEL = "not forwarded"  # on your cable, when you keep what you intercept

# Events that are a host's answer to an ARP packet, and those that are traffic.
ARP_VERDICTS = ("accepted", "rejected", "ignored")
ECHOES = ("echo", "echo_reply", "hop", "hop_reply")
TRAFFIC = ("delivered", "intercepted", "forwarded", "dropped", "no_entry", "timeout")

WHY: Dict[str, str] = {
    "asked": "To send to an IP on its own network a host needs the MAC, so it asks everyone.",
    "answered": "The owner of the address answers, and the host that asked keeps the answer in its table.",
    "unanswered": "No host on this network owns that address.",
    "echo": "A ping asks a host to answer.",
    "hop": "A probe with a short life dies on the way, and the machine where it dies answers.",
    "hop_reply": "That machine is on the way to the address.",
    "echo_reply": "The host is there: it answered.",
    "sent": "Anyone on the LAN can send an ARP reply; nothing checks who sent it.",
    "accepted": "ARP has no authentication, so the host believed the reply and updated its table.",
    "rejected": "The entry is static (locked), so the host ignores replies that disagree with it.",
    "ignored": "A reply only updates an entry the host already has. It did not ask for this address.",
    "delivered": "The sender's ARP table had the real owner's MAC, so the frame went to the right host.",
    "intercepted": (
        "The sender's ARP table pointed the IP at another host's MAC, so the frame went there "
        "instead."
    ),
    "forwarded": "Forwarding is on, so your machine passed the frame on. Both ends notice nothing.",
    "forwarding": "Your machine decides whether traffic it intercepts reaches the host it was meant for.",
    "timeout": "No answer came back, so the host gave up.",
    "dropped": "No host owns that MAC, so the frame went nowhere.",
    "no_entry": "Without an ARP entry the sender does not know which MAC to send to.",
    "defence": "A static entry cannot be changed by ARP replies.",
}

READ_ONLY: Dict[str, str] = {
    "help": "Listed the commands you can use.",
    "ip": "You looked up your own IP and MAC address.",
    "arp-scan": "You listed the other hosts on the network.",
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
    return {"text": level.goal_text, "met": bool(steps) and steps[-1]["met"], "steps": steps}


def _name_at(net: Network, ip: Optional[str]) -> str:
    """The host that really owns ``ip``, for use in a sentence: "the gateway"."""
    host = net.host_by_ip(ip) if ip else None
    return f"the {host.name}" if host else str(ip)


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


def flow_states(net: Network, level: Level) -> List[Json]:
    """Where each of the level's flows goes now.

    ``state`` is normal, poisoned (its next frame comes to you) or intercepted (one has).
    ``lost`` says that it does not get to its destination: you keep it, or it is the
    answer to a request that you keep.
    """
    out = []
    me = net.host(level.attacker)
    for f in level.flows():
        sender = net.host(f.via)
        state = "normal"
        if sender.arp_table.get(f.hop) == me.mac:
            to = net.host(f.dst).ip
            taken = any(c.by == me.name and c.src == f.src and c.dest_ip == to for c in net.captured)
            state = "intercepted" if taken else "poisoned"
        out.append({"src": f.src, "dst": f.dst, "via": f.via, "state": state, "answers": f.answers,
                    "lost": state != "normal" and not me.forwarding})
    kept = {(f["src"], f["dst"]) for f in out if f["lost"] and not f["answers"]}
    for f in out:
        if f["answers"] and (f["dst"], f["src"]) in kept:
            f.update(state="none", lost=True)
    return out


# When flows share a cable, it shows the first of these that applies.
LINK_ORDER = ("intercepted", "poisoned", "normal", "bypassed", "idle")


def link_states(net: Network, level: Level) -> List[Json]:
    """The state of every cable, by link id, from what the level's flows do on it.

    A diverted flow marks the cables to you. If you pass it on, it is normal traffic from
    there; if you keep it, the cables it no longer reaches are ``bypassed``. The label
    names an attack on your own cable, and a bypassed cable.
    """
    states: Dict[str, set] = {link_id: {"idle"} for link_id, _, _ in level.links}
    kept = False
    for flow in flow_states(net, level):
        usual = _cables(level, flow["src"], flow["dst"])
        used: List[str] = []
        if flow["state"] == "normal":
            for link_id in usual:
                states[link_id].add("normal")
            continue
        if flow["state"] != "none":
            used = _cables(level, flow["src"], level.attacker)
            for link_id in used:
                states[link_id].add(flow["state"])
        if flow["lost"]:
            kept = True
            for link_id in set(usual) - set(used):
                states[link_id].add("bypassed")
        else:
            for link_id in _cables(level, level.attacker, flow["dst"]):
                states[link_id].add("normal")
    out = []
    for link_id, a, b in level.links:
        state = next(s for s in LINK_ORDER if s in states[link_id])
        label = None
        if state == "bypassed" or (state == "poisoned" and level.attacker in (a, b)):
            label = state
        elif state == "intercepted" and level.attacker in (a, b):
            label = INTERCEPT_LABEL if kept else state
        out.append({"id": link_id, "state": state, "label": label})
    return out


def locked_by_defence(net: Network, level: Level) -> Optional[Json]:
    """The entry the level's defence locks, as {host, of}: "victim" and "gateway"."""
    for action in level.defence:
        if isinstance(action, SetStaticEntry):
            owner = net.host_by_ip(action.ip)
            return {"host": action.host, "of": owner.name if owner else action.ip}
    return None


def status_json(net: Network, level: Level, goal_met: bool, defence: bool) -> Json:
    """The line under the map. ``state`` is goal, poisoned, defended or normal."""
    flows = flow_states(net, level)
    taken = [f for f in flows if f["state"] == "intercepted"]
    fooled = next((f for f in flows if f["state"] == "poisoned"), None)
    lock = locked_by_defence(net, level) if defence else None
    if taken:
        whose = f"{taken[0]['src']}'s traffic" if len(taken) == 1 else "both directions"
        text = f"{whose} captured, " + ("not forwarded" if taken[0]["lost"] else "passed on")
        return {"state": "goal", "text": f"Goal reached, {text}" if goal_met else _cap(text)}
    if fooled:
        return {"state": "poisoned", "text": f"{_cap(fooled['via'])} poisoned, its {fooled['dst']} "
                                             "traffic now comes to you"}
    if lock:
        return {"state": "defended", "text": f"Defended, {lock['host']}'s {lock['of']} entry is locked"}
    if flows:
        return {"state": "normal", "text": f"Normal, {flows[0]['src']} talking to {flows[0]['dst']}"}
    return {"state": "normal", "text": "Normal"}


def topology(net: Network, level: Level) -> Json:
    """What the map is drawn from: hosts, the points where cables meet, and cables."""
    hosts = []
    for name, (x, y) in level.layout.items():
        h = net.host(name)
        hosts.append({
            "id": name, "name": name, "role": level.roles[name], "ip": h.ip, "mac": h.mac,
            "icon": level.icons.get(name, "laptop"), "x": x, "y": y,
            "show_table": name in level.show_tables,
        })
    return {
        "hosts": hosts,
        "junctions": [{"id": name, "x": x, "y": y} for name, (x, y) in level.junctions.items()],
        "links": [{"id": link_id, "a": a, "b": b} for link_id, a, b in level.links],
    }


def frames_json(net: Network, player: str) -> List[Json]:
    """Every frame the player's network card saw, oldest first, numbered from 1.

    That is broadcasts, frames delivered to it (also those meant for someone else) and
    frames it sent. A frame passed on is listed once, with what happened to it.
    """
    seen = [f for f in net.frames if player in f.seen_by]
    return [{"n": n, "src": f.src, "dst": f.dst, "type": f.kind, "payload": f.payload,
             "broadcast": f.dst == BROADCAST, "encrypted": f.encrypted, "fate": f.fate or None}
            for n, f in enumerate(seen, start=1)]


def snapshot(
    session: Session, level: Level, prev: Optional[Network] = None, defence: bool = False
) -> Json:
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
            "name": name, "role": level.roles[name], "ip": h.ip, "mac": h.mac,
            "arp": rows, "known": name in session.discovered,
        })
    snap = redact({
        "level": {
            "id": level.id, "title": level.title, "briefing": list(level.briefing),
            "goal_text": level.goal_text, "allowed": sorted(level.allowed),
            # Only how many: the text is sent one hint at a time, when asked for.
            "hint_counts": [len(s.hints) for s in level.goal_steps],
            "has_example": bool(level.walkthrough),
            "intro": {"beats": list(level.intro.beats), "scene": list(level.intro.scene)},
            "tour_notes": dict(level.tour_notes),
            "defence_locks": locked_by_defence(net, level),
        },
        "topology": topology(net, level),
        "player": level.attacker,
        "hosts": hosts,
        "links": link_states(net, level),
        "forwarding": net.host(level.attacker).forwarding,
        "captured_count": sum(1 for c in net.captured if c.by == session.attacker),
        "goal": goal,
        "status": status_json(net, level, goal["met"], defence),
        "teaching_view": True,
        "defence": defence,
        "clock": net.clock,
    }, undiscovered(session))
    # A frame may repeat an address the player typed; the map does not show it for that.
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

def event_json(event: Event) -> Json:
    return {
        "kind": event.kind,
        "text": event.text,
        "why": WHY.get(event.kind, ""),
        "host": event.host,
        "src": event.src,
        "dst": event.dst,
        "ip": event.ip,
        "trace": [{"check": s.check, "result": s.result} for s in event.trace],
    }


def animations_for(events: Tuple[Event, ...], level: Level, lan: Tuple[Host, ...] = ()) -> List[Json]:
    """The packets to move on the map: one per ARP verdict or arrival, from the events.

    Traffic you intercept is ``intercepted``, or ``kept`` if you do not pass it on.
    ``lan`` are the hosts a broadcast reaches. ``path`` is every point the packet passes, hosts and junctions, ends included.
    """
    out = []
    passed_on = any(e.kind == "forwarded" for e in events)
    for e in events:
        if e.kind == "asked":
            # A broadcast: one packet to every other host on the LAN, all at the same time.
            out += [{"from": e.src, "to": h.name, "kind": "arp", "outcome": "asked",
                     "label": f"who has {e.ip}?", "path": route(level, e.src, h.name), "together": True}
                    for h in lan if h.name != e.src]
            continue
        if e.src is None or e.dst is None:
            continue
        if e.kind in ARP_VERDICTS or e.kind == "answered":
            kind, label = "arp", f"{e.ip} is at {e.mac}"
        elif e.kind in ECHOES:
            kind, label = "echo", e.payload
        elif e.kind in TRAFFIC:
            kind, label = "traffic", e.payload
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
    if status == "unknown":
        return _fb("error", f"'{name}' is not a command here.",
                   "Type help to see the commands for this level.")
    if status == "not_allowed":
        return _fb("error", f"'{name}' exists but is not available in this level.",
                   "Type help to see the commands for this level.")
    if status == "usage":
        return _fb("error", f"{name} needs different arguments. {first}", NOTHING_CHANGED)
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
        return _fb("warn", f"The {who} refused the reply: its entry for {ip} is locked.", NOTHING_CHANGED)
    if verdict.kind == "ignored":
        return _fb("warn", f"The {who} has no entry for {ip} and did not ask for one, so it ignored your reply.",
                   NOTHING_CHANGED)
    if not changes:
        return _fb("info", f"The {who} accepted the reply, but it already had that entry.",
                   NOTHING_CHANGED)
    owner = net.host_by_mac(mac)
    if owner is None:
        return _fb("warn", f"The {who} now thinks {ip} is at {mac}, a MAC nobody owns.",
                   "Its traffic for that IP will be dropped."
                   + _tip(level, "ip", " ip addr shows your own MAC."), True)
    if owner.name != new.attacker:
        return _fb("warn", f"The {who} now thinks {ip} is at {owner.name}'s MAC.",
                   "That MAC is not yours, so the traffic will not come to you."
                   + _tip(level, "ip", " Check ip addr."), True)

    flows = level.flows()
    claimed = _name_at(net, ip)
    mine = next((f for f in flows if (f.via, f.hop) == (who, ip)), None)
    if not flows or mine:
        carries = f"The {mine.src}'s" if mine else "Its"
        return _fb("success", f"The {who} now believes {claimed} is at your MAC.",
                   f"{carries} next {level.traffic.get(mine.src if mine else who, 'traffic')} will come to you."
                   + _tip(level, "wait", " Try wait."), True)
    # The reply worked, but not on an entry this level is about.
    wanted = next((f for f in flows if f.via == who), None)
    if wanted is not None:
        real = _name_at(net, wanted.hop)
        return _fb("warn", f"The {who} now sends traffic for {ip} to you.",
                   f"The {who}'s {level.traffic.get(who, 'traffic')} goes to {real}, "
                   f"so claim {real}'s IP.", True)
    want = flows[0]
    return _fb("warn", f"You poisoned the {who}'s ARP table.",
               f"The goal is the {want.src}'s traffic to the {want.dst}, so poison the {want.via}.", True)


def traffic_feedback(new: Session, level: Level, events: Tuple[Event, ...]) -> Json:
    """Where scheduled traffic ended up, there and back."""
    def what(e: Event) -> str:
        return f"the {e.src}'s {level.traffic.get(e.src, 'traffic')}"

    mine = [e for e in events if e.kind == "intercepted" and e.dst == new.attacker]
    failed = next((e for e in events if e.kind == "timeout"), None)
    if mine:
        taken = " and ".join(what(e) for e in mine)
        them = "it" if len(mine) == 1 else "them"
        if new.network.host(new.attacker).forwarding:
            missed = next((e for e in events if e.kind == "delivered"), None)
            return _fb("success", f"You captured {taken} and passed {them} on.",
                       _cap(f"{what(missed)} went past you, straight to the {missed.dst}.") if missed
                       else "Nobody noticed anything.", True)
        return _fb("success", f"You captured {taken} and did not pass {them} on.",
                   f"The {failed.src}'s connection timed out." if failed
                   else f"It never reached the {mine[0].hop}.", True)
    event = next((e for e in events if e.kind in TRAFFIC), events[-1])
    if event.kind == "intercepted":
        return _fb("warn", f"{_cap(what(event))} went to the {event.dst}, not to you or the {event.hop}.",
                   _tip(level, "ip", "Use your own MAC from ip addr. ") + NOTHING_CHANGED)
    if event.kind == "delivered":
        return _fb("info", f"The {event.src}'s traffic went to the real {event.hop}. You captured nothing. "
                           "Redirect it first.", NOTHING_CHANGED)
    if event.kind == "dropped":
        return _fb("warn", f"{_cap(what(event))} went to a MAC nobody owns and was dropped.",
                   _tip(level, "ip", "Use your own MAC from ip addr. ") + NOTHING_CHANGED)
    return _fb("warn", f"The {event.src} found no host at {event.ip}, so nothing was sent.", NOTHING_CHANGED)


def echo_feedback(events: Tuple[Event, ...]) -> Json:
    """A ping or a traceroute that was answered."""
    event = events[-1]
    if event.kind == "hop_reply":
        hops = [e.ip for e in events if e.kind == "hop_reply"]
        if len(hops) == 1:
            return _fb("info", f"{event.ip} is one hop away: it is on your own network.")
        return _fb("info", f"Traffic to {event.ip} goes through {hops[0]} first.",
                   f"{hops[0]} is this network's router, also called its gateway.")
    return _fb("info", f"{event.ip} answered your ping.",
               "Your machine now knows the MAC it needs to reach it.")


# ----- defended replay -----------------------------------------------------

def winning_lines(level: Level, history: Tuple[str, ...]) -> List[str]:
    """The lines of ``history`` that did something on the network and won the level, in order.

    ``history`` is re-run on a fresh, undefended session (the simulation is
    deterministic). Only lines that ran cleanly and caused events are kept, stopping as
    soon as the goal is met. Returns [] if the history never wins.
    """
    session = level.new_session()
    kept: List[str] = []
    for line in history:
        before = session
        session, _, status = session.step_with_status(line)
        if status == STATUS_OK and new_events(before, session):
            kept.append(line)
            if goal_json(session.network, level)["met"]:
                return kept
    return []


def build_frames(level: Level, lines: List[str], defence: bool) -> Tuple[Session, Json, List[Json]]:
    """Run ``lines`` on a fresh copy of the level, one frame per line.

    The copy has nothing to do with the live game. Returns the final session, the
    starting snapshot and the frames.
    """
    session = level.new_session(defence=defence)
    start = snapshot(session, level, defence=defence)
    frames = []
    for line in lines:
        session, response = run_line(level, session, line, defence=defence)
        frames.append({"line": line, **response})
    return session, start, frames


def build_example(level: Level) -> Json:
    """The worked example: the level's walkthrough on an undefended copy, with captions."""
    steps = level.walkthrough
    session, start, frames = build_frames(level, [s.line for s in steps], defence=False)
    frames = [
        {**f, "caption": s.caption, "result": s.result, "title": s.title,
         "notes": [{"part": part, "meaning": meaning} for part, meaning in s.notes],
         "packet_label": s.packet_label, "spot": list(s.spot)}
        for f, s in zip(frames, steps)
    ]
    met = goal_json(session.network, level)["met"]
    return {
        "mode": "example",
        "source": "walkthrough",
        "lines": [s.line for s in steps],
        "start": start,
        "frames": frames,
        "goal_met": met,
        "summary": "That is the whole attack. Now reset and try it yourself." if met
        else "The worked example did not reach the goal.",
    }


def build_replay(level: Level, history: Tuple[str, ...]) -> Json:
    """Re-run the winning lines against the defended network, one frame per line.

    Uses the student's own lines when they won the level, otherwise the level's
    recorded solution. A final ``tcpdump`` frame shows what was captured.
    """
    lines = winning_lines(level, history)
    source = "yours"
    if not lines:
        lines = winning_lines(level, level.solution)
        source = "recorded"
    if "tcpdump" in level.allowed:
        lines = [*lines, "tcpdump"]

    session, start, frames = build_frames(level, lines, defence=True)

    met = goal_json(session.network, level)["met"]
    rejected = next((e for f in frames for e in f["events"] if e["kind"] == "rejected"), None)
    if rejected:
        owner = session.network.host_by_ip(rejected["ip"])
        summary = (f"The {rejected['host']} has a static (locked) ARP entry for {rejected['ip']}, "
                   "so it rejected the forged reply. ")
        if met:
            summary += "The attack still worked another way."
        else:
            summary += (f"Its traffic kept going to the real {owner.name if owner else 'owner'} "
                        "and nothing was captured.")
    elif met:
        summary = "The defence did not stop this attack."
    else:
        summary = "Nothing was captured with the defence on."
    return {
        "mode": "defended",
        "source": source,
        "lines": lines,
        "start": start,
        "frames": frames,
        "goal_met": met,
        "summary": summary,
    }


# ----- one command, end to end ---------------------------------------------

def run_line(level: Level, session: Session, line: str, defence: bool = False) -> Tuple[Session, Json]:
    """Run one line and build the full response for the browser."""
    new, output, status = session.step_with_status(line)
    try:
        words = shlex.split(line)
    except ValueError:
        words = []
    name = words[0] if words else ""
    output = [o for o in output if o != EXIT_MARKER]
    changes = arp_changes(session.network, new.network)

    events = new_events(session, new)
    last = events[-1] if events else None
    if status != STATUS_OK:
        feedback = error_feedback(status, name, output, new.network, level)
    elif last and last.kind in ARP_VERDICTS:
        feedback = arp_feedback(new, level, last, changes)
    elif last and last.kind in TRAFFIC:
        feedback = traffic_feedback(new, level, events)
    elif last and last.kind in ECHOES:
        feedback = echo_feedback(events)
    elif last and last.kind == "forwarding":
        feedback = _fb("info", output[0], changed=True)
    elif name == "exit":
        feedback = _fb("info", "There is no exit here. Use Reset to start again.", NOTHING_CHANGED)
    else:
        feedback = _fb("info", READ_ONLY.get(name, f"Ran {name}."), NOTHING_CHANGED)

    before_goal = goal_json(session.network, level)["met"]
    snap = snapshot(new, level, prev=session.network, defence=defence)
    if snap["goal"]["met"] and not before_goal:
        feedback = {**feedback, "level": "success",
                    "message": feedback["message"] + " Goal complete!"}
    return new, {
        **redact({
            "status": status,
            "output": output,
            "events": [event_json(e) for e in events],
            "feedback": feedback,
            "changes": changes,
            "animations": animations_for(events, level, new.network.lan()),
        }, undiscovered(new, typed=True)),
        "snapshot": snap,
    }

