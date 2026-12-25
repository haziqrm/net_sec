"""Commands of the ARP course: ping, arp -a, traceroute, arp-reply, forward.

They act on the simulated network only, and their output is short and plain. Lines that
start with "[sim]" tell what happened on the network rather than what a tool printed.
"""

from __future__ import annotations

import ipaddress
from dataclasses import replace
from typing import TYPE_CHECKING, Dict, List, Tuple

from playground.engine.actions import ForgeArpReply, Ping, SetForwarding, Traceroute
from playground.engine.engine import apply
from playground.engine.events import Event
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
        if session.lists("nmap"):
            raise unknown_host(ip)
        raise CommandError(f"No host answers at {ip}. `ping` and `traceroute` help find hosts.")
    return host


def unknown_host(ip: str) -> CommandError:
    """For an address the player has not found, on a level that has nmap to find it with."""
    return CommandError(f"No host known at {ip}. `nmap -sn <network>` finds the hosts.")


def known_host(session: Session, ip: str) -> Host:
    """Like ``find_host``. On a level with nmap, the host must have been discovered first."""
    host = find_host(session, ip)
    if session.lists("nmap") and host.name not in session.discovered:
        raise unknown_host(ip)
    return host


def other_host(session: Session, ip: str) -> Host:
    """Like ``find_host``, but not your own machine."""
    if ip == require_host(session.network, session.attacker).ip:
        raise CommandError(f"{ip} is your own address. Try another host.")
    return find_host(session, ip)


def seen(events: Tuple[Event, ...]) -> List[str]:
    """The hosts that answered, so that their addresses are now known."""
    return [e.src for e in events if e.kind in ("answered", "echo_reply", "hop_reply")]


def asked(events: Tuple[Event, ...]) -> List[str]:
    """What an ARP lookup did, if the command needed one."""
    return [f"{SIM} {e.text}" for e in events if e.kind in ("asked", "answered", "alarm")]


# ----- commands ------------------------------------------------------------

def run_ping(session: Session, args: List[str]) -> Output:
    """``ping <ip>``: see whether a host answers. Finds its MAC with ARP first."""
    if len(args) != 1:
        raise UsageError
    host = other_host(session, args[0])
    net, events = apply(session.network, Ping(session.attacker, host.ip))
    return (replace(session, network=net, last_events=events).discover(*seen(events)),
            [*asked(events), f"64 bytes from {host.ip}: icmp_seq=1 time=1 ms"])


def run_traceroute(session: Session, args: List[str]) -> Output:
    """``traceroute <ip>``: the machines traffic to an address passes."""
    if len(args) != 1:
        raise UsageError
    host = other_host(session, args[0])
    net, events = apply(session.network, Traceroute(session.attacker, host.ip))
    hops = [e.ip for e in events if e.kind == "hop_reply"]
    return (replace(session, network=net, last_events=events).discover(*seen(events)),
            [*asked(events), f"traceroute to {host.ip}", *(f" {n}  {ip}" for n, ip in enumerate(hops, start=1))])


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
    owners = (session.network.host_by_ip(ip) for ip in me.arp_table)
    return session.discover(*(h.name for h in owners if h is not None)), lines


def parse_reply_args(args: List[str]) -> Tuple[str, str]:
    """(target, claimed) from ``--to <ip> --claim <ip>``, in either order."""
    options: Dict[str, str] = {}
    words = iter(args)
    for word in words:
        value = next(words, None)
        if word not in ("--to", "--claim") or word in options or value is None:
            raise UsageError
        options[word] = value
    if len(options) != 2:
        raise UsageError
    return options["--to"], options["--claim"]


def run_arp_reply(session: Session, args: List[str]) -> Output:
    """``arp-reply``: tell a host that an address is at your MAC. Nobody asked."""
    to_ip, claim_ip = parse_reply_args(args)
    me = require_host(session.network, session.attacker)
    if to_ip == me.ip:
        raise CommandError(f"{to_ip} is your own address. Send the reply to the host you want to fool.")
    if claim_ip == me.ip:
        raise CommandError(f"{claim_ip} is your own address. To intercept the victim you have to claim "
                           "someone else's, the machine it sends its traffic to.")
    target, claimed = known_host(session, to_ip), known_host(session, claim_ip)
    if not target.on_lan:
        raise CommandError(f"{to_ip} is not on your network. ARP only reaches hosts on the same network.")
    net, events = apply(session.network, ForgeArpReply(session.attacker, target.name, claimed.ip))
    return (replace(session, network=net, last_events=events),
            [f"sent to {target.ip}: {claimed.ip} is at {me.mac}",
             *(f"{SIM} {e.text}" for e in events if e.kind != "sent")])


def run_forward(session: Session, args: List[str]) -> Output:
    """``forward on`` or ``forward off``: what happens to the traffic you intercept."""
    if args not in (["on"], ["off"]):
        raise UsageError
    on = args == ["on"]
    net, events = apply(session.network, SetForwarding(session.attacker, on))
    return (replace(session, network=net, last_events=events),
            [f"Forwarding is {args[0]}: traffic you intercept is {'passed on' if on else 'dropped'}."])


register(Command("ping", "ping <ip>", "See if a host answers.", run_ping))
register(Command("arp", "arp -a", "Show your own ARP table.", run_arp))
register(Command("traceroute", "traceroute <ip>", "List the hops to an address.", run_traceroute))
register(Command(
    "arp-reply", "arp-reply --to <ip> --claim <ip>", "Claim an address as yours.", run_arp_reply,
))
register(Command("forward", "forward on|off", "Pass on what you intercept?", run_forward))
