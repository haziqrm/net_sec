"""Traffic between hosts: every sender on the LAN trusts its ARP table for where a frame goes.

Traffic to a machine beyond the gateway goes to the gateway's MAC first. The answer comes
back through the gateway, which looks the receiver up in its own table. So each direction
depends on one table, and changing that table redirects that direction.
"""

from __future__ import annotations

import hashlib
from typing import Optional

from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host, resolve
from playground.engine.protocols.icmp import next_hop
from playground.engine.state import Captured, Frame, Network

WEB = "HTTP"
CIPHER_BYTES = 16
ENCRYPTED_DATA = f"encrypted data ({CIPHER_BYTES} bytes)"  # said in place of a payload


def scramble(text: str) -> str:
    """What encrypted ``text`` looks like on the wire: bytes that say nothing about it.

    Always the same for the same text, so games can be replayed. It stands in for real
    encryption: nothing in the simulation can turn it back.
    """
    return hashlib.sha256(text.encode()).digest()[:CIPHER_BYTES].hex(" ")


def send_traffic(
    net: Network, sender_name: str, dest_ip: str, payload: str, reply: Optional[str] = None,
    encrypted: bool = False,
) -> tuple[Network, tuple[Event, ...]]:
    """Send ``payload``, and bring back ``reply`` if there is one and the payload arrives.

    With ``encrypted``, both are scrambled here, before the network or an event sees them.
    """
    if encrypted:
        payload, reply = scramble(payload), None if reply is None else scramble(reply)
    sender = require_host(net, sender_name)
    hop = next_hop(net, sender_name, dest_ip)
    net, events, arrived = _cross_lan(net, sender_name, hop, sender_name, dest_ip, payload, encrypted)
    if reply is None:
        return net, events

    dest = net.host_by_ip(dest_ip)
    if arrived and dest is not None:
        # The answer enters the LAN at the gateway, or starts there if both ends are on it.
        router = net.host_by_ip(hop) if hop != dest_ip else dest
        net, back, arrived = _cross_lan(net, router.name, sender.ip, dest.name, sender.ip, reply, encrypted)
        events += back
    if not arrived:
        net = net.with_timeout(sender_name)
        events += (Event("timeout", f"{sender_name} got no answer from {dest_ip}: the connection timed out",
                         sender_name, (Step(f"an answer from {dest_ip} reached {sender_name}", False),),
                         src=sender_name, ip=dest_ip, encrypted=encrypted),)
    return net, events


def _cross_lan(
    net: Network, from_name: str, hop_ip: str, origin: str, dest_ip: str, payload: str, encrypted: bool
) -> tuple[Network, tuple[Event, ...], bool]:
    """Send one frame across the LAN from ``from_name`` to the host at ``hop_ip``.

    ``origin`` and ``dest_ip`` are the ends of the whole trip. Returns whether the payload
    got to its destination.
    """
    net, mac, asked = resolve(net, from_name, hop_ip)
    owner, dest = net.host_by_ip(hop_ip), net.host_by_ip(dest_ip)
    about = {"src": origin, "ip": dest_ip, "mac": mac, "payload": payload,
             "hop": owner.name if owner else None, "encrypted": encrypted}
    said = ENCRYPTED_DATA if encrypted else repr(payload)
    trace: tuple[Step, ...] = ()
    if dest is not None and hop_ip != dest_ip:
        trace += (Step(f"{dest_ip} is on {from_name}'s own network", False),
                  Step("so it is sent to the gateway", hop_ip))
    trace += (Step(f"{from_name} has an ARP entry for {hop_ip}", mac is not None),)
    if mac is None:
        text = f"{from_name} found no host at {dest_ip}; nothing sent"
        return net, (*asked, Event("no_entry", text, from_name, trace, **about)), False

    receiver = net.host_by_mac(mac)
    trace += (Step(f"MAC {from_name} uses for {hop_ip}", mac),)
    trace += (Step(f"MAC {mac} belongs to a host", receiver.name if receiver else False),)
    if receiver is None or dest is None or owner is None:
        text = f"frame from {from_name} to {mac} reached no host; dropped"
        return net, (*asked, Event("dropped", text, from_name, trace, **about)), False

    is_owner = receiver.name == owner.name
    trace += (Step(f"{receiver.name} owns {hop_ip}", is_owner),)
    origin_ip = require_host(net, origin).ip
    seen = frozenset({from_name, receiver.name})
    if is_owner:
        net = net.with_frame(Frame(origin_ip, dest_ip, WEB, payload, seen, encrypted))
        text = f"{origin} -> {dest.name}: {said} delivered"
        return net, (*asked, Event("delivered", text, dest.name, trace, dst=dest.name, **about)), True

    trace += (Step(f"{receiver.name} forwards traffic for others", receiver.forwarding),)
    net = net.with_captured(Captured(by=receiver.name, src=origin, dest_ip=dest_ip, payload=payload, encrypted=encrypted))
    net = net.with_frame(Frame(origin_ip, dest_ip, WEB, payload, seen, encrypted,
                               fate="forwarded" if receiver.forwarding else "dropped"))
    text = f"{receiver.name} intercepted {said} from {origin} meant for {dest_ip}"
    events = (*asked, Event("intercepted", text, receiver.name, trace, dst=receiver.name, **about))
    if not receiver.forwarding:
        return net, events, False
    passed = Event("forwarded", f"{receiver.name} passes it on to {dest.name}", receiver.name, trace,
                   dst=dest.name, **{**about, "src": receiver.name, "mac": owner.mac})
    return net, (*events, passed), True
