"""ARP Level 1 commands: ip addr, arp-scan, arpspoof, wait, tcpdump, show-arp, explain.

The attacker has one network card, eth0, so ``-i eth0`` (as the real tcpdump
and arpspoof take it) is accepted and changes nothing.

Output is plain and short. ``show-arp`` and ``explain`` show things a real
attacker could not see, so they start with "[teaching view]".
"""

from __future__ import annotations

import re
from dataclasses import replace
from typing import TYPE_CHECKING, Dict, List, Tuple

from playground.engine.actions import ForgeArpReply, Tick
from playground.engine.engine import apply
from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host
from playground.engine.protocols.traffic import ENCRYPTED_DATA
from playground.engine.state import Host, Network
from playground.shell.commands.tcp import TCP_WHY
from playground.shell.registry import Command, CommandError, UsageError, register

if TYPE_CHECKING:
    from playground.shell.session import Session

TEACHING = "[teaching view]"
SIM = "[sim]"
IFACE = "eth0"  # the attacker's one network card, as ip addr prints it
MAC_PATTERN = re.compile(r"^[0-9a-f]{2}(:[0-9a-f]{2}){5}$")

Output = Tuple["Session", List[str]]


# ----- helpers -------------------------------------------------------------

def ip_key(ip: str) -> Tuple[int, ...]:
    """Sort key so 10.0.0.10 comes after 10.0.0.9."""
    return tuple(int(part) if part.isdigit() else 0 for part in ip.split("."))


def host_at(net: Network, ip: str) -> Host:
    """The host that owns ``ip``, or a CommandError."""
    host = net.host_by_ip(ip)
    if host is None:
        raise CommandError(f"no host with address {ip}")
    return host


def drop_interface(args: List[str]) -> List[str]:
    """Remove one ``-i eth0`` from ``args``; any other interface is an error."""
    if "-i" not in args:
        return args
    at = args.index("-i")
    if at + 1 >= len(args):
        raise UsageError
    name = args[at + 1]
    if name != IFACE:
        raise CommandError(f"no interface named {name} (this machine has only {IFACE})")
    return args[:at] + args[at + 2:]


def parse_spoof_args(args: List[str]) -> Tuple[str, str, str]:
    """Return (target_ip, mac, host_ip) from ``-t <ip> --mac <mac> <ip>``, in any order."""
    args = drop_interface(args)
    options: Dict[str, str] = {}
    positional: List[str] = []
    words = iter(args)
    for word in words:
        if word in ("-t", "--mac"):
            value = next(words, None)
            if value is None or word in options:
                raise UsageError
            options[word] = value
        else:
            positional.append(word)
    if set(options) != {"-t", "--mac"} or len(positional) != 1:
        raise UsageError
    return options["-t"], options["--mac"], positional[0]


def yes_no(step: Step) -> str:
    """A trace result as text: booleans read as yes / no."""
    if isinstance(step.result, str):
        return step.result
    return "yes" if step.result else "no"


# ----- commands ------------------------------------------------------------

def run_ip(session: Session, args: List[str]) -> Output:
    """``ip addr``: your own IP and MAC."""
    if args != ["addr"]:
        raise UsageError
    me = require_host(session.network, session.attacker)
    return session, [f"{IFACE}  ip {me.ip}  mac {me.mac}"]


def run_arp_scan(session: Session, args: List[str]) -> Output:
    """``arp-scan -l``: every other host on the local network. Changes nothing."""
    if args != ["-l"]:
        raise UsageError
    others = sorted(
        (h for h in session.network.hosts.values() if h.name != session.attacker),
        key=lambda h: ip_key(h.ip),
    )
    return session.discover(*(h.name for h in others)), [f"{h.ip}  {h.mac}" for h in others] + [f"{len(others)} hosts found"]


def run_arpspoof(session: Session, args: List[str]) -> Output:
    """``arpspoof -t <target-ip> --mac <mac> <host-ip>``: send one forged ARP reply."""
    target_ip, mac, host_ip = parse_spoof_args(args)
    net = session.network
    target, impersonated = host_at(net, target_ip), host_at(net, host_ip)
    mac = mac.lower()
    if not MAC_PATTERN.match(mac):
        raise CommandError(f"invalid mac address {mac}")
    action = ForgeArpReply(
        sender=session.attacker, target=target.name, claimed_ip=impersonated.ip, claimed_mac=mac
    )
    new_net, events = apply(net, action)
    results = [f"{SIM} {e.text}" for e in events if e.kind != "sent"]
    new = replace(session, network=new_net, last_events=events)
    return new, [f"sent: {impersonated.ip} is at {mac}", *results]


PASSED_BY = ("delivered", "dropped", "no_entry")  # traffic that did not reach the attacker


def hide_contents(event: Event, unseen: str) -> Event:
    """``event`` with ``unseen`` in place of what the traffic says, in its text as well."""
    said = ENCRYPTED_DATA if event.encrypted else repr(event.payload)
    return replace(event, text=event.text.replace(said, unseen), payload=unseen, encrypted=False)


def run_wait(session: Session, args: List[str]) -> Output:
    """Let time pass: apply the next scheduled action, if any.

    The schedule repeats: the action moves to the back of the queue, so the victim
    logs in again on every wait and a student can retry after a mistake.
    Where hosts speak TCP a tick passes after it, also when nothing is scheduled.
    """
    if args:
        raise UsageError
    new_net, scheduled, events = session.network, session.scheduled, ()
    if scheduled:
        action, rest = scheduled[0], scheduled[1:]
        new_net, events = apply(new_net, action)
        scheduled = (*rest, action)
    new_net, passed = apply(new_net, Tick())
    events += passed
    if not events:
        return replace(session, network=new_net, scheduled=scheduled), ["nothing happens"]
    if session.unseen:
        events = tuple(hide_contents(e, session.unseen) if e.kind in PASSED_BY else e for e in events)
    new = replace(session, network=new_net, scheduled=scheduled, last_events=events)
    return new, [f"{SIM} {e.text}" for e in events]


def run_tcpdump(session: Session, args: List[str]) -> Output:
    """``tcpdump [-i eth0]``: traffic you received that was meant for someone else."""
    if drop_interface(args):
        raise UsageError
    net = session.network
    mine = [c for c in net.captured if c.by == session.attacker]
    if not mine:
        return session, ["no packets captured"]
    lines = []
    for c in mine:
        src = net.host(c.src)
        lines.append(f"{src.ip if src else c.src} -> {c.dest_ip}: {ENCRYPTED_DATA if c.encrypted else c.payload}")
    return session, lines


def run_show_arp(session: Session, args: List[str]) -> Output:
    """Any host's ARP table. A real attacker could not see this."""
    if len(args) != 1:
        raise UsageError
    host = session.network.host(args[0])
    if host is None:
        raise CommandError(f"no host named {args[0]}")
    lines = [TEACHING]
    for ip in sorted(host.arp_table, key=ip_key):
        mac = host.arp_table[ip]
        locked = " (locked)" if host.static_entries.get(ip) == mac else ""
        lines.append(f"{ip} -> {mac}{locked}")
    if not host.arp_table:
        lines.append("(empty)")
    return session, lines


def run_explain(session: Session, args: List[str]) -> Output:
    """The checks behind what the last command caused, event by event, as numbered steps.

    What happened over TCP also has its reason, before the steps.
    """
    if args:
        raise UsageError
    if not session.last_events:
        return session, ["nothing to explain yet"]
    lines = [TEACHING]

    def add(title: str, trace: Tuple[Step, ...], why: str = "") -> None:
        lines.extend([title, why] if why else [title])
        lines.extend(f"{i}. {step.check}: {yes_no(step)}" for i, step in enumerate(trace, start=1))

    for event in session.last_events:
        if event.trace and event.kind != "alarm":
            add(event.text, event.trace, TCP_WHY.get(event.kind, ""))
    # Then what an address monitor made of each ARP reply, whether or not it raised an alarm.
    for event in session.last_events:
        if event.monitor:
            add(f"Monitor: a reply says {event.ip} is at {event.mac}", event.monitor)
    return session, lines


register(Command("ip", "ip addr", "Show your IP and MAC address.", run_ip))
register(Command("arp-scan", "arp-scan -l", "Find the other hosts on the network.", run_arp_scan))
register(Command(
    "arpspoof", "arpspoof -t <target-ip> --mac <mac> <host-ip>",
    "Tell <target-ip> that <host-ip> is at <mac>.", run_arpspoof,
))
register(Command("wait", "wait", "Let time pass until the next event.", run_wait))
register(Command("tcpdump", "tcpdump", "Show traffic you have intercepted.", run_tcpdump))
register(Command(
    "show-arp", "show-arp <host-name>", f"{TEACHING} Show a host's ARP table.", run_show_arp,
))
register(Command(
    "explain", "explain", "See the checks behind the last event.", run_explain,
))
