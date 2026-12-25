"""Ping and traceroute: ask a host whether it is there, and which machines lead to it.

Answers go straight back to the machine that asked, the way the question came, without an
ARP lookup of their own.

``send_ping`` is a ping between hosts on the internet, where the sender can claim any source
address and the answers go there. What is simplified: every host of a network answers a ping
to its broadcast address, which real ones are set up not to do any more, and a broadcast
address does nothing else.
"""

from __future__ import annotations

from typing import Optional

from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host, resolve
from playground.engine.protocols.claims import claimed_sources
from playground.engine.protocols.link import arrive, carries, is_full, send_out, unsent
from playground.engine.state import Frame, Host, Network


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


def echo(net: Network, by: Host, source_ip: str, to: Optional[Host], dest_ip: str, payload: str,
         batch: int) -> tuple[Network, bool]:
    """Put one packet of a ping on the wire. False if the link of the host it is for was full."""
    net_link = to is not None and to.name != by.name
    lost = net_link and is_full(to)
    seen = frozenset({by.name} | ({to.name} if to and not lost else set()))
    if net_link:
        net = arrive(net, to)
    return net.with_frame(Frame(source_ip, dest_ip, "ICMP", payload, seen, batch=batch)), not lost


def send_ping(net: Network, sender_name: str, dest_ip: str, source_ip: Optional[str] = None,
              count: int = 1) -> tuple[Network, tuple[Event, ...]]:
    """Send ``count`` pings; every host at ``dest_ip`` answers whoever they say they are from.

    One event is about the pings and one sums up the answers, however many there are.
    """
    sender, group = require_host(net, sender_name), net.group_at(dest_ip)
    asked_host = group or net.host_by_ip(dest_ip)
    if any(h is not None and h.on_lan for h in (sender, asked_host)):
        raise ValueError("send-ping on the local network is not available yet.")
    members = group.group.members if group else (dest_ip,) if asked_host else ()
    asked = count
    net, count = send_out(net, sender, asked)
    if not count:
        return net, (unsent(sender),)
    batch = len(net.frames)  # no other flood starts at the same frame
    sources = claimed_sources(net, sender, source_ip, count)
    arrived = replies = lost = 0
    for source in sources:
        net, there = echo(net, sender, source, asked_host and net.host(asked_host.name), dest_ip, "echo request", batch)
        arrived += there
        for member in members if there else ():
            net, fits = echo(net, asked_host, member, net.host_by_ip(source), source, "echo reply", batch)
            replies += 1
            lost += not fits

    pings = f"{count} ping{'' if count == 1 else 's'}" if count == asked else f"{count} of {asked} pings"
    sent = f"{pings} sent to {dest_ip}" + ("" if count == asked else f" (your link carries {carries(sender.uplink)})")
    claimed = None if source_ip == sender.ip else source_ip
    about = {"ip": dest_ip, "source": claimed}
    ping_about = {**about, "src": sender_name, "dst": asked_host.name if asked_host else None, "count": count,
                  "asked": None if count == asked else asked, "lost": count - arrived if asked_host else 0}
    if asked_host is None:
        return net, (Event("ping_no_host", f"{sent}: no answer", trace=(
            Step(f"a host has the address {dest_ip}", False),), **ping_about),)
    if not arrived:
        return net, (Event("ping_lost", f"{sent}: the link there is full, so {'it was' if count == 1 else 'they were'} lost", trace=(
            Step("there is room for another", False),), **ping_about),)
    several = len(set(sources)) > 1
    target = None if several else net.host_by_ip(sources[0])
    to = "the claimed addresses" if several else "you" if claimed is None else sources[0]
    hosts = f"{len(members)} host{'' if len(members) == 1 else 's'}"
    text = f"{sent}: {hosts} sent {replies} repl{'y' if replies == 1 else 'ies'} to {to}"
    if lost:
        text += f", whose link was full and lost {lost}"
    trace = (Step(f"{dest_ip} is a broadcast address", group is not None), Step("hosts that answer each ping", str(len(members))),
             Step("the source the pings claim", "a different one each" if several else sources[0]), Step("replies", str(replies)))
    if lost:
        trace = (*trace, Step("replies the full link lost", str(lost)))
    said = "" if claimed is None else f" that {'says it is' if count == 1 else 'say they are'} from " + ("different addresses" if several else sources[0])
    return net, (
        Event("ping", f"{sender_name} sends {count} ping{'' if count == 1 else 's'} to {dest_ip}{said}", sender_name, **ping_about),
        Event("ping_replies", text, asked_host.name, trace, src=asked_host.name, dst=target.name if target else None,
              count=replies, lost=lost, hosts=len(members), **about))
