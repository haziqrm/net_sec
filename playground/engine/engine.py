"""apply(state, action) -> (new_state, events)."""

from __future__ import annotations

from dataclasses import replace
from typing import Iterable

from playground.engine.actions import (
    Action, Connect, ForgeArpReply, Ping, SendAck, SendPing, SendSyn, SendTraffic, SetForwarding, SetStaticEntry,
    Tick, Traceroute,
)
from playground.engine.events import Event
from playground.engine.monitor import observe
from playground.engine.packets import forge_reply
from playground.engine.protocols.arp import receive_arp, require_host
from playground.engine.protocols.icmp import ping, send_ping, traceroute
from playground.engine.protocols.tcp import connect, send_ack, send_syn, tick
from playground.engine.protocols.traffic import send_traffic
from playground.engine.state import Frame, Network


def apply(net: Network, action: Action) -> tuple[Network, tuple[Event, ...]]:
    """Apply one action, returning the new network and the events it caused."""
    new_net, events = _apply(net, action)
    return observe(new_net, events, type(action).__name__)


def _apply(net: Network, action: Action) -> tuple[Network, tuple[Event, ...]]:
    """What the action does on the network, before a monitor looks at it."""
    if isinstance(action, ForgeArpReply):
        sender = require_host(net, action.sender)
        target = require_host(net, action.target)
        pkt = forge_reply(sender, target, action.claimed_ip, action.claimed_mac)
        sent = Event(
            "sent",
            f"{sender.name} sends ARP reply to {target.name}: {pkt.psrc} is at {pkt.hwsrc}",
            sender.name,
            src=sender.name, dst=target.name, ip=pkt.psrc, mac=pkt.hwsrc,
        )
        net = net.with_frame(Frame(sender.ip, target.ip, "ARP", f"{pkt.psrc} is at {pkt.hwsrc}",
                                   frozenset({sender.name, target.name})))
        new_net, events = receive_arp(net, target.name, pkt)
        return new_net, (sent, *(replace(e, src=sender.name) for e in events))

    if isinstance(action, Ping):
        return ping(net, action.sender, action.dest_ip)

    if isinstance(action, Traceroute):
        return traceroute(net, action.sender, action.dest_ip)

    if isinstance(action, SendTraffic):
        return send_traffic(net, action.sender, action.dest_ip, action.payload, action.reply,
                            action.encrypted)

    if isinstance(action, SetStaticEntry):
        host = require_host(net, action.host)
        defence = Event(
            "defence",
            f"{host.name} locks ARP entry {action.ip} -> {action.mac}",
            host.name,
        )
        return net.with_host(host.with_static(action.ip, action.mac)), (defence,)

    if isinstance(action, SetForwarding):
        host = require_host(net, action.host)
        text = f"{host.name} " + ("passes on" if action.on else "drops") + " the traffic it intercepts"
        return net.with_host(replace(host, forwarding=action.on)), (Event("forwarding", text, host.name),)

    if isinstance(action, Connect):
        return connect(net, action.client, action.dest_ip, action.port)

    if isinstance(action, SendSyn):
        return send_syn(net, action.sender, action.dest_ip, action.port, action.source_ip, action.count)

    if isinstance(action, SendAck):
        return send_ack(net, action.sender, action.dest_ip, action.port, action.ack, action.source_ip)

    if isinstance(action, SendPing):
        return send_ping(net, action.sender, action.dest_ip, action.source_ip, action.count)

    if isinstance(action, Tick):
        return tick(net)

    raise TypeError(f"unknown action: {action!r}")


def run(net: Network, actions: Iterable[Action]) -> tuple[Network, tuple[Event, ...]]:
    """Apply actions in order, returning the final network and all events."""
    events: tuple[Event, ...] = ()
    for action in actions:
        net, new_events = apply(net, action)
        events += new_events
    return net, events
