"""``nmap -sn <network>``: the hosts that answer on a network.

A model of one use of the real tool: it lists the hosts on your own network and does
nothing else. It sends nothing on the simulated network and has no other options.
"""

from __future__ import annotations

import ipaddress
import re
from typing import TYPE_CHECKING, List, Tuple

from playground.shell.commands.arp import ip_key
from playground.shell.registry import Command, UsageError, register

if TYPE_CHECKING:
    from playground.shell.session import Session

CIDR = re.compile(r"^[0-9.]+/[0-9]{1,2}$")


def run_nmap(session: Session, args: List[str]) -> Tuple[Session, List[str]]:
    """List every host on the LAN with an address in the network, and discover it."""
    if len(args) != 2 or args[0] != "-sn" or not CIDR.match(args[1]):
        raise UsageError
    try:
        network = ipaddress.IPv4Network(args[1], strict=False)  # 10.0.0.9/24 will do, as in the real tool
    except ValueError:
        raise UsageError from None
    up = sorted((h for h in session.network.lan() if ipaddress.IPv4Address(h.ip) in network),
                key=lambda h: ip_key(h.ip))
    lines: List[str] = []
    for h in up:
        lines += [f"Nmap scan report for {h.ip}", "Host is up."]
        if h.name != session.attacker:
            lines.append(f"MAC Address: {h.mac}")
    n = network.num_addresses
    lines.append(f"Nmap done: {n} IP address{'' if n == 1 else 'es'} ({len(up)} host{'' if len(up) == 1 else 's'} up)")
    return session.discover(*(h.name for h in up)), lines


register(Command("nmap", "nmap -sn <network>", "Lists the hosts that answer on a network.", run_nmap,
                 listed_only=True))
