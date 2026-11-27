"""Turns shell sessions into JSON for the browser: snapshot, changes, animations, feedback.

Everything here is pure. The engine and shell are used as they are; nothing in
this module changes how they behave.

Where a packet came from and went to (for the map animation) is not stored on
engine events, so it is worked out here from what the engine guarantees:

* ``arpspoof`` applies one ``ForgeArpReply``. The engine returns a ``sent`` event
  (host = sender) followed by the target's reaction (host = target).
* ``wait`` applies ``session.scheduled[0]``, a ``SendTraffic``. The engine returns
  one event: ``delivered`` / ``intercepted`` (host = receiver) or ``no_entry`` /
  ``dropped`` (host = sender).
"""

from __future__ import annotations

import shlex
from typing import Any, Dict, List, Optional, Tuple

from playground.engine.actions import SendTraffic
from playground.engine.events import Event
from playground.engine.goals import check_goal
from playground.engine.state import Network
from playground.levels.arp_level1 import Level
from playground.shell.commands.arp import ip_key, parse_spoof_args
from playground.shell.registry import EXIT_MARKER
from playground.shell.session import STATUS_OK, Session

Json = Dict[str, Any]

NOTHING_CHANGED = "Nothing changed on the network."
INTERCEPT_LABEL = "captured (not forwarded)"

WHY: Dict[str, str] = {
    "sent": "Anyone on the LAN can send an ARP reply; nothing checks who sent it.",
    "accepted": "ARP has no authentication, so the host believed the reply and updated its table.",
    "rejected": "The entry is static (locked), so the host ignores replies that disagree with it.",
    "ignored": "Only ARP replies change the table in this simulation.",
    "delivered": "The sender's ARP table had the real owner's MAC, so the frame went to the right host.",
    "intercepted": (
        "The sender's ARP table pointed the IP at another host's MAC, so the frame went there "
        "instead. This level does not forward it on."
    ),
    "dropped": "No host owns that MAC, so the frame went nowhere.",
    "no_entry": "Without an ARP entry the sender does not know which MAC to send to.",
    "defence": "A static entry cannot be changed by ARP replies.",
}

READ_ONLY: Dict[str, str] = {
    "help": "Listed the commands you can use.",
    "ip": "You looked up your own IP and MAC address.",
    "arp-scan": "You listed the other hosts on the network.",
    "tcpdump": "You checked for traffic you have intercepted.",
    "show-arp": "Teaching view: you looked inside a host's ARP table.",
    "explain": "Teaching view: the checks behind the last event.",
}


# ----- snapshot ------------------------------------------------------------

def _goal_parts(level: Level) -> Tuple[str, str, str]:
    """(victim, impersonated ip, attacker) from the level's arp_poisoned goal step."""
    spec = next(s.spec for s in level.goal_steps if s.spec["type"] == "arp_poisoned")
    return spec["victim"], spec["ip"], spec["attacker"]


def goal_json(net: Network, level: Level) -> Json:
    steps = [{"text": s.text, "met": check_goal(net, s.spec)} for s in level.goal_steps]
    return {"text": level.goal_text, "met": steps[-1]["met"], "steps": steps}


def link_states(net: Network, level: Level) -> List[Json]:
    """Logical links between the three hosts, coloured by what the victim's traffic does."""
    victim, ip, attacker = _goal_parts(level)
    gateway = net.host_by_ip(ip)
    poisoned = check_goal(
        net, {"type": "arp_poisoned", "victim": victim, "ip": ip, "attacker": attacker}
    )
    captured = check_goal(net, {"type": "traffic_captured", "attacker": attacker, "src": victim})
    if poisoned and captured:
        v_a, label = "intercepted", INTERCEPT_LABEL
    elif poisoned:
        v_a, label = "poisoned", None
    else:
        v_a, label = "idle", None
    return [
        {"a": victim, "b": gateway.name, "state": "bypassed" if poisoned else "normal", "label": None},
        {"a": victim, "b": attacker, "state": v_a, "label": label},
        {"a": attacker, "b": gateway.name, "state": "idle", "label": None},
    ]


def snapshot(
    session: Session, level: Level, prev: Optional[Network] = None, defence: bool = False
) -> Json:
    """Everything the map draws. Rows that differ from ``prev`` are marked ``changed``."""
    net = session.network
    hosts = []
    for name, (x, y) in level.layout.items():
        h = net.host(name)
        before = prev.host(name) if prev is not None else None
        rows = []
        for ip in sorted(h.arp_table, key=ip_key):
            mac = h.arp_table[ip]
            owner = net.host_by_mac(mac)
            rows.append({
                "ip": ip,
                "mac": mac,
                "owner": owner.name if owner else None,
                "locked": h.static_entries.get(ip) == mac,
                "changed": before is not None and before.arp_table.get(ip) != mac,
            })
        hosts.append({
            "name": name, "role": level.roles[name], "ip": h.ip, "mac": h.mac,
            "x": x, "y": y, "arp": rows,
        })
    return {
        "level": {
            "id": level.id, "title": level.title, "briefing": list(level.briefing),
            "goal_text": level.goal_text, "allowed": sorted(level.allowed),
            "hints": [list(s.hints) for s in level.goal_steps],
            "intro": {"beats": list(level.intro.beats), "scene": list(level.intro.scene)},
            "tour_notes": dict(level.tour_notes),
        },
        "hosts": hosts,
        "links": link_states(net, level),
        "captured_count": sum(1 for c in net.captured if c.by == session.attacker),
        "goal": goal_json(net, level),
        "teaching_view": True,
        "defence": defence,
        "clock": net.clock,
    }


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

def event_json(event: Event, src: Optional[str], dst: Optional[str]) -> Json:
    return {
        "kind": event.kind,
        "text": event.text,
        "why": WHY.get(event.kind, ""),
        "host": event.host,
        "src": src,
        "dst": dst,
        "trace": [{"check": s.check, "result": s.result} for s in event.trace],
    }


def infer_spoof(events: Tuple[Event, ...], args: List[str]) -> Tuple[List[Json], List[Json]]:
    """Events and animations for one ``arpspoof``: sender -> target, then the target's verdict."""
    if len(events) != 2 or events[0].kind != "sent":
        return [event_json(e, None, None) for e in events], []
    sent, verdict = events
    src, dst = sent.host, verdict.host
    _, mac, host_ip = parse_spoof_args(args)
    anim = {"from": src, "to": dst, "kind": "arp", "outcome": verdict.kind,
            "label": f"{host_ip} is at {mac.lower()}"}
    return [event_json(sent, src, dst), event_json(verdict, src, dst)], [anim]


def infer_traffic(
    events: Tuple[Event, ...], action: Optional[SendTraffic]
) -> Tuple[List[Json], List[Json]]:
    """Events and animations for one ``wait`` that applied ``action``."""
    if action is None or len(events) != 1:
        return [event_json(e, None, None) for e in events], []
    (event,) = events
    src = action.sender
    if event.kind in ("delivered", "intercepted"):
        dst = event.host
        anim = [{"from": src, "to": dst, "kind": "traffic", "outcome": event.kind,
                 "label": action.payload}]
        return [event_json(event, src, dst)], anim
    return [event_json(event, src, None)], []


# ----- feedback ------------------------------------------------------------

def _fb(level: str, message: str, hint: Optional[str] = None, changed: bool = False) -> Json:
    return {"level": level, "message": message, "hint": hint, "changed": changed}


def error_feedback(status: str, name: str, output: List[str]) -> Json:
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
        hint = "A MAC is six pairs of hex digits, like aa:bb:cc:dd:ee:ff. ip addr shows yours."
    elif first.startswith("no host with address"):
        hint = "arp-scan -l lists the hosts on this network."
    elif first.startswith("no host named"):
        hint = "Host names on this network: victim, gateway, attacker."
    else:
        hint = None
    return _fb("error", first or "That did not work.", hint)


def spoof_feedback(new: Session, level: Level, args: List[str],
                   events: Tuple[Event, ...], changes: List[Json]) -> Json:
    victim, ip, attacker = _goal_parts(level)
    target_ip, mac, host_ip = parse_spoof_args(args)
    mac = mac.lower()
    net = new.network
    target = net.host_by_ip(target_ip)
    my_mac = net.host(attacker).mac
    verdict = events[-1].kind if events else ""
    if verdict == "rejected":
        return _fb("warn", f"The {target.name} refused the reply: its entry for {host_ip} is locked.",
                   NOTHING_CHANGED)
    if not changes:
        return _fb("info", f"The {target.name} accepted the reply, but it already had that entry.",
                   NOTHING_CHANGED)
    owner = net.host_by_mac(mac)
    if owner is None:
        return _fb("warn", f"The {target.name} now thinks {host_ip} is at {mac}, a MAC nobody owns.",
                   "Its traffic for that IP will be dropped. ip addr shows your own MAC.", True)
    if mac != my_mac:
        return _fb("warn", f"The {target.name} now thinks {host_ip} is at {owner.name}'s MAC.",
                   "That MAC is not yours, so the traffic will not come to you. Check ip addr.", True)
    if target.name != victim:
        return _fb("warn", f"You poisoned the {target.name}'s ARP table.",
                   "The goal is the victim's traffic to the gateway, so poison the victim.", True)
    if host_ip != ip:
        return _fb("warn", f"The victim now sends traffic for {host_ip} to you.",
                   "The victim's login goes to the gateway, so claim the gateway's IP.", True)
    return _fb("success", "The victim now believes the gateway is at your MAC.",
               "Its next login will come to you. Try wait.", True)


def wait_feedback(events: Tuple[Event, ...]) -> Json:
    kind = events[0].kind if events else ""
    if kind == "intercepted":
        return _fb("success", "You intercepted the victim's login. It never reached the gateway.",
                   "Run tcpdump to read it.", True)
    if kind == "delivered":
        return _fb("info", "The victim's login went straight to the gateway.",
                   "The victim still has the gateway's real MAC. " + NOTHING_CHANGED)
    if kind == "dropped":
        return _fb("warn", "The victim's login went to a MAC nobody owns and was dropped.",
                   "Use your own MAC from ip addr. " + NOTHING_CHANGED)
    if kind == "no_entry":
        return _fb("warn", "The victim has no ARP entry for the gateway, so nothing was sent.",
                   NOTHING_CHANGED)
    return _fb("info", "Time passed.", NOTHING_CHANGED)


# ----- defended replay -----------------------------------------------------

REPLAY_COMMANDS = ("arpspoof", "wait")


def _command_name(line: str) -> str:
    try:
        words = shlex.split(line)
    except ValueError:
        return ""
    return words[0] if words else ""


def winning_lines(level: Level, history: Tuple[str, ...]) -> List[str]:
    """The student's state-changing lines that won the level, in order.

    ``history`` is re-run on a fresh, undefended session (the simulation is
    deterministic). Only ``arpspoof`` and ``wait`` lines that ran cleanly are kept,
    stopping as soon as the goal is met. Returns [] if the history never wins.
    """
    session = level.new_session()
    kept: List[str] = []
    for line in history:
        session, _, status = session.step_with_status(line)
        if status == STATUS_OK and _command_name(line) in REPLAY_COMMANDS:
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
        lines = [l for l in level.solution if _command_name(l) in REPLAY_COMMANDS]
        source = "recorded"
    lines = [*lines, "tcpdump"]

    session, start, frames = build_frames(level, lines, defence=True)

    met = goal_json(session.network, level)["met"]
    rejected = [e for f in frames for e in f["events"] if e["kind"] == "rejected"]
    if rejected:
        victim, ip, _ = _goal_parts(level)
        summary = (
            f"The {victim} has a static (locked) ARP entry for {ip}, so it rejected the forged "
            f"reply. Its traffic kept going to the real gateway and nothing was captured."
        )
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
    name, args = (words[0], words[1:]) if words else ("", [])
    output = [o for o in output if o != EXIT_MARKER]
    changes = arp_changes(session.network, new.network)

    events: List[Json] = []
    animations: List[Json] = []
    if status != STATUS_OK:
        feedback = error_feedback(status, name, output)
    elif name == "arpspoof":
        events, animations = infer_spoof(new.last_events, args)
        feedback = spoof_feedback(new, level, args, new.last_events, changes)
    elif name == "wait":
        action = session.scheduled[0] if session.scheduled else None
        new_events = new.last_events if action is not None else ()
        events, animations = infer_traffic(new_events, action)
        feedback = wait_feedback(new_events)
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
        "status": status,
        "output": output,
        "events": events,
        "feedback": feedback,
        "changes": changes,
        "animations": animations,
        "snapshot": snap,
    }

