"""Commands of the ARP course: ping.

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
from playground.shell.commands.arp import SIM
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


register(Command("ping", "ping <ip>", "See if a host answers.", run_ping))
