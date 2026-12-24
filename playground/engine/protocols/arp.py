"""ARP behaviour: asking for an address, the weakness, and the defences."""

from __future__ import annotations

from typing import Optional

from playground.engine.events import Event, Step
from playground.engine.packets import ARP_REPLY, ArpPacket
from playground.engine.state import BROADCAST, Captured, Frame, Host, Network


def require_host(net: Network, name: str) -> Host:
    """Return the named host, or raise ValueError if it is not on the network."""
    host = net.host(name)
    if host is None:
        raise ValueError(f"no host named {name!r} on this network")
    return host


def resolve(
    net: Network, asker_name: str, ip: str
) -> tuple[Network, Optional[str], tuple[Event, ...]]:
    """The MAC ``asker_name`` uses for ``ip``, asking the LAN if it has no entry.

    The question goes to every host on the LAN, the owner answers only the asker, and the
    asker caches the answer. The MAC is None if nobody owns ``ip``.
    """
    asker = require_host(net, asker_name)
    known = asker.arp_table.get(ip)
    if known is not None:
        return net, known, ()

    trace = (Step(f"{asker_name} has an ARP entry for {ip}", False),)
    asked = Event("asked", f"{asker_name} asks everyone: who has {ip}?", asker_name, trace,
                  src=asker_name, ip=ip)
    net = net.with_frame(Frame(asker.ip, BROADCAST, "ARP", f"who has {ip}? tell {asker.ip}",
                               frozenset(h.name for h in net.lan())))
    owner = next((h for h in net.lan() if h.ip == ip), None)
    if owner is None:
        return net, None, (asked, Event("unanswered", f"nobody answers for {ip}", asker_name, ip=ip))

    net = net.with_frame(Frame(owner.ip, asker.ip, "ARP", f"{ip} is at {owner.mac}",
                               frozenset({owner.name, asker_name})))
    trace = (Step(f"{asker_name} asked for {ip}", True), Step("decision", "ACCEPT: update ARP table"))
    answered = Event("answered", f"{owner.name} answers {asker_name}: {ip} is at {owner.mac}",
                     asker_name, trace, src=owner.name, dst=asker_name, ip=ip, mac=owner.mac)
    return net.with_host(asker.with_arp(ip, owner.mac)), owner.mac, (asked, answered)


def receive_arp(net: Network, host_name: str, pkt: ArpPacket) -> tuple[Network, tuple[Event, ...]]:
    """Have ``host_name`` process a reply it did not ask for.

    It updates the entry it has for that address unless the entry is locked. Without an
    entry it ignores the reply.
    """
    host = require_host(net, host_name)
    is_reply = pkt.op == ARP_REPLY
    about = {"dst": host_name, "ip": pkt.psrc, "mac": pkt.hwsrc}
    trace: tuple[Step, ...] = (Step("packet is an ARP reply (op=2)", is_reply),)
    if not is_reply:
        trace += (Step("decision", "IGNORE"),)
        event = Event("ignored", f"{host_name} ignores ARP packet with op={pkt.op}", host_name, trace, **about)
        return net, (event,)

    locked = host.static_entries.get(pkt.psrc)
    trace += (Step(f"{pkt.psrc} has a static (locked) entry", locked is not None),)
    if locked is not None:
        matches = pkt.hwsrc == locked
        trace += (Step(f"claimed MAC {pkt.hwsrc} equals locked MAC {locked}", matches),)
        if not matches:
            trace += (Step("decision", "REJECT"),)
            text = (
                f"{host_name} rejects reply: {pkt.psrc} is locked to {locked}, "
                f"refusing {pkt.hwsrc}"
            )
            return net, (Event("rejected", text, host_name, trace, **about),)

    has_entry = pkt.psrc in host.arp_table
    trace += (Step(f"{host_name} has an ARP entry for {pkt.psrc}", has_entry),)
    if not has_entry:
        trace += (Step("decision", "IGNORE"),)
        text = f"{host_name} ignores reply: it has no entry for {pkt.psrc} and did not ask"
        return net, (Event("ignored", text, host_name, trace, **about),)

    trace += (Step("decision", "ACCEPT: update ARP table"),)
    new_net = net.with_host(host.with_arp(pkt.psrc, pkt.hwsrc))
    text = f"{host_name} accepts reply: {pkt.psrc} is now at {pkt.hwsrc}"
    return new_net, (Event("accepted", text, host_name, trace, **about),)


def deliver(
    net: Network, sender_name: str, dest_ip: str, payload: str
) -> tuple[Network, tuple[Event, ...]]:
    """Send ``payload`` to ``dest_ip`` using the sender's ARP table to pick the MAC."""
    net, mac, asked = resolve(net, sender_name, dest_ip)
    about = {"src": sender_name, "ip": dest_ip, "mac": mac, "payload": payload}
    trace: tuple[Step, ...] = (Step(f"{sender_name} has an ARP entry for {dest_ip}", mac is not None),)
    if mac is None:
        text = f"{sender_name} found no host at {dest_ip}; nothing sent"
        return net, (*asked, Event("no_entry", text, sender_name, trace, **about),)

    receiver = net.host_by_mac(mac)
    trace += (Step(f"MAC {sender_name} uses for {dest_ip}", mac),)
    trace += (Step(f"MAC {mac} belongs to a host", receiver.name if receiver else False),)
    if receiver is None:
        text = f"frame from {sender_name} to {mac} reached no host; dropped"
        return net, (*asked, Event("dropped", text, sender_name, trace, **about),)

    is_owner = receiver.ip == dest_ip
    trace += (Step(f"{receiver.name} owns {dest_ip}", is_owner),)
    if is_owner:
        text = f"{sender_name} -> {receiver.name}: {payload!r} delivered"
        return net, (*asked, Event("delivered", text, receiver.name, trace, dst=receiver.name, **about),)

    captured = Captured(by=receiver.name, src=sender_name, dest_ip=dest_ip, payload=payload)
    text = f"{receiver.name} intercepted {payload!r} from {sender_name} meant for {dest_ip}"
    return net.with_captured(captured), (*asked, Event("intercepted", text, receiver.name, trace, dst=receiver.name, **about),)
