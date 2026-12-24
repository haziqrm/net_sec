"""Commands of the ARP course: ping, arp -a.

They act on the simulated network only, and their output is short and plain. Lines that
start with "[sim]" tell what happened on the network rather than what a tool printed.
"""

from __future__ import annotations

import ipaddress
from dataclasses import replace
from typing import TYPE_CHECKING, List, Tuple

from playground.engine.actions import Ping
from playground.engine.engine import apply
from playground.engine.protocols.arp import require_host
from playground.engine.state import Host
from playground.shell.commands.arp import SIM, ip_key
from playground.shell.registry import Command, CommandError, UsageError, register

if TYPE_CHECKING:
    from playground.shell.session import Session

Output = Tuple["Session", List[str]]


# ----- helpers -------------------------------------------------------------

def find_host(session: Session, ip: str) -> Host:
    """The host that answers at ``ip``, or a CommandError that says how to find one."""
    try:
        ipaddress.IPv4Address(ip)
    except ValueError:
        raise CommandError(f"{ip} is not an IP address. An address looks like 10.0.0.5.") from None
    host = session.network.host_by_ip(ip)
    if host is None:
        raise CommandError(f"No host answers at {ip}. `ping` and `traceroute` help find hosts.")
    return host


# ----- commands ------------------------------------------------------------

def run_ping(session: Session, args: List[str]) -> Output:
    """``ping <ip>``: see whether a host answers. Finds its MAC with ARP first."""
    if len(args) != 1:
        raise UsageError
    if args[0] == require_host(session.network, session.attacker).ip:
        raise CommandError(f"{args[0]} is your own address. Ping another host.")
    host = find_host(session, args[0])
    net, events = apply(session.network, Ping(session.attacker, host.ip))
    asked = [f"{SIM} {e.text}" for e in events if e.kind in ("asked", "answered")]
    return (replace(session, network=net, last_events=events),
            [*asked, f"64 bytes from {host.ip}: icmp_seq=1 time=1 ms"])


def run_arp(session: Session, args: List[str]) -> Output:
    """``arp -a``: your own ARP table, with the type of each entry."""
    if args != ["-a"]:
        raise UsageError
    me = require_host(session.network, session.attacker)
    if not me.arp_table:
        return session, ["Your ARP table is empty: you have not sent to any host yet."]
    lines = [f"{'ADDRESS':<16}{'MAC':<19}TYPE"]
    for ip in sorted(me.arp_table, key=ip_key):
        kind = "static" if me.static_entries.get(ip) == me.arp_table[ip] else "dynamic"
        lines.append(f"{ip:<16}{me.arp_table[ip]:<19}{kind}")
    return session, lines


register(Command("ping", "ping <ip>", "See if a host answers.", run_ping))
register(Command("arp", "arp -a", "Show your own ARP table.", run_arp))
