"""Ping and traceroute: ask a host whether it is there, and which machines lead to it.

Answers go straight back to the machine that asked, the way the question came, without an
ARP lookup of their own.
"""

from __future__ import annotations

from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host, resolve
from playground.engine.state import Frame, Network


def next_hop(net: Network, sender_name: str, dest_ip: str) -> str:
    """The LAN address ``sender_name`` sends to for ``dest_ip``: its own, or the gateway's."""
    sender = require_host(net, sender_name)
    dest = net.host_by_ip(dest_ip)
    if dest is None or dest.on_lan or sender.gateway is None:
        return dest_ip
    return sender.gateway


def ping(net: Network, sender_name: str, dest_ip: str) -> tuple[Network, tuple[Event, ...]]:
    """An echo request to ``dest_ip`` and its answer, after an ARP request if one is needed."""
    sender = require_host(net, sender_name)
    dest = net.host_by_ip(dest_ip)
    hop = next_hop(net, sender_name, dest_ip)
    net, mac, events = resolve(net, sender_name, hop)
    if mac is None or dest is None:
        return net, events
    seen = frozenset({sender_name})
    net = net.with_frame(Frame(sender.ip, dest_ip, "ICMP", "echo request", seen | {dest.name}))
    net = net.with_frame(Frame(dest_ip, sender.ip, "ICMP", "echo reply", seen | {dest.name}))
    trace = (Step(f"MAC {sender_name} uses for {hop}", mac), Step(f"a host owns {dest_ip}", dest.name))
    return net, (
        *events,
        Event("echo", f"{sender_name} pings {dest_ip}", sender_name, trace,
              src=sender_name, dst=dest.name, ip=dest_ip, mac=mac, payload="ping"),
        Event("echo_reply", f"{dest.name} answers from {dest_ip}", sender_name, trace,
              src=dest.name, dst=sender_name, ip=dest_ip, payload="answer"),
    )


def traceroute(net: Network, sender_name: str, dest_ip: str) -> tuple[Network, tuple[Event, ...]]:
    """One "hop" and "hop_reply" pair for each machine on the way to ``dest_ip``."""
    sender = require_host(net, sender_name)
    hop = next_hop(net, sender_name, dest_ip)
    net, mac, events = resolve(net, sender_name, hop)
    if mac is None:
        return net, events
    for n, ip in enumerate(dict.fromkeys((hop, dest_ip)), start=1):
        host = net.host_by_ip(ip)
        if host is None:
            break
        seen = frozenset({sender_name, host.name})
        answer = "echo reply" if ip == dest_ip else "time exceeded"
        net = net.with_frame(Frame(sender.ip, dest_ip, "ICMP", f"echo request, ttl {n}", seen))
        net = net.with_frame(Frame(ip, sender.ip, "ICMP", answer, seen))
        trace = (Step(f"MAC {sender_name} uses for {hop}", mac),
                 Step(f"machine {n} on the way to {dest_ip}", host.name))
        events += (
            Event("hop", f"{sender_name} sends a probe that lives for {n} hop{'s' if n > 1 else ''}",
                  sender_name, trace, src=sender_name, dst=host.name, ip=ip, payload=f"ttl {n}"),
            Event("hop_reply", f"{host.name} answers from {ip}: hop {n}",
                  sender_name, trace, src=host.name, dst=sender_name, ip=ip, payload=f"hop {n}"),
        )
    return net, events
