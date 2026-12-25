"""TCP: how a server opens a connection, and what it keeps while it waits.

A server that answers a SYN keeps a record of it, a half-open connection, until the last
part of the handshake arrives or it gives up. It has room for a few of them only.

What is simplified:

- Commands name no source port, so a connection is known by the client's address and the
  server's port. Several half-open ones from one address stand for different source ports.
- Time moves in ticks, one for each ``wait``. A handshake that works takes no time.
- A server without room drops the SYN, and the client fails at once instead of trying again.
- A host that gets a SYN/ACK and does not go on with the handshake says nothing, also when it
  sent the SYN itself and when it never sent one. A real one would send a reset, which frees
  the server's place at once.
- Spoofed packets always arrive: no network on the way checks the source address.
- A server ignores an ACK it was not waiting for. A real one would send a reset.
- Hosts on the internet reach each other directly. TCP on the local network, where ARP
  decides where a packet goes, is not modelled yet.

An event never mentions a sequence number: everybody is told about events. The numbers are in
the frames, which are only shown to a host that saw them.
"""

from __future__ import annotations

import ipaddress
import random
from dataclasses import replace
from typing import Optional

from playground.engine.actions import RANDOM_SOURCE
from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host
from playground.engine.state import Connection, Frame, HalfOpen, Host, Network, Segment

TCP = "TCP"
CLIENT_SEQ = 1000  # every client starts here
RANDOM_NETWORK = ipaddress.IPv4Network("198.18.0.0/15")  # made-up sources; no level has a host in it

# Why a connection was refused (``Network.refused``).
QUEUE_FULL = "queue"
CLOSED = "closed"
NO_HOST = "no_host"

Result = tuple[Network, tuple[Event, ...]]


def describe(s: Segment) -> str:
    """A segment as one line: "SYN port 80 seq 1000"."""
    ack = "" if s.ack is None else f" ack {s.ack}"
    return f"{s.flags} port {s.port} seq {s.seq}{ack}" + (f" {s.data!r}" if s.data else "")


def carry(net: Network, sender_name: str, source_ip: str, dest_ip: str, segment: Segment,
          batch: Optional[int] = None) -> Network:
    """Put a segment on the wire. ``source_ip`` is who it says it is from.

    The sender's card sees it, and so does the host at ``dest_ip``. Nobody else does.
    """
    sender, dest = require_host(net, sender_name), net.host_by_ip(dest_ip)
    if sender.on_lan or (dest is not None and dest.on_lan):
        raise ValueError("TCP on the local network is not available yet.")
    seen = frozenset({sender_name} | ({dest.name} if dest else set()))
    return net.with_frame(Frame(source_ip, dest_ip, TCP, describe(segment), seen, segment=segment, batch=batch))


def receive_syn(net: Network, server: Host, source_ip: str, port: int, seq: int,
                batch: Optional[int] = None) -> tuple[Network, Optional[HalfOpen], Event]:
    """Have a listening ``server`` take a SYN: keep a half-open connection, or drop it if full.

    It answers ``source_ip``, whoever really sent the SYN.
    """
    stack = server.tcp
    used, room = len(stack.half_open), len(stack.half_open) < stack.queue_size
    trace = (Step(f"{server.name} listens on port {port}", True),
             Step("half-open connections", f"{used} of {stack.queue_size}"),
             Step("there is room for another", room))
    client = net.host_by_ip(source_ip)
    about = {"host": server.name, "ip": source_ip, "src": server.name, "dst": client.name if client else None}
    if not room:
        text = f"{server.name} has no room for another half-open connection: SYN from {source_ip} dropped"
        return net, None, Event("syn_dropped", text, trace=(*trace, Step("decision", "DROP")), **about)
    entry = HalfOpen(source_ip, port, client_next=seq + 1, server_seq=stack.next_isn)
    net = net.with_host(replace(server, tcp=replace(
        stack, half_open=(*stack.half_open, entry), next_isn=stack.next_isn + stack.isn_step)))
    net = carry(net, server.name, server.ip, source_ip, Segment(port, "SYN/ACK", entry.server_seq, entry.client_next), batch)
    text = f"{server.name} answers {source_ip} and waits for the last ACK"
    return net, entry, Event("half_open", text, trace=(*trace, Step("decision", "KEEP and answer")), **about)


def receive_ack(net: Network, server: Host, source_ip: str, port: int, ack: int) -> tuple[Network, bool]:
    """Have ``server`` take the last part of a handshake. True if that opened the connection.

    It does if the server is waiting for this address and ``ack`` is the number it sent plus one.
    """
    stack = server.tcp
    entry = next((e for e in stack.half_open
                  if (e.client_ip, e.port, e.server_seq + 1) == (source_ip, port, ack)), None)
    if entry is None:
        return net, False
    others = tuple(c for c in stack.connections if (c.client_ip, c.port) != (source_ip, port))
    opened = Connection(source_ip, port, entry.client_next, entry.server_seq + 1)
    return net.with_host(replace(server, tcp=replace(
        stack, half_open=tuple(e for e in stack.half_open if e is not entry),
        connections=(*others, opened)))), True


def connect(net: Network, client_name: str, dest_ip: str, port: int) -> Result:
    """Open a connection the honest way: SYN, SYN/ACK, ACK."""
    client, server = require_host(net, client_name), net.host_by_ip(dest_ip)
    net = carry(net, client_name, client.ip, dest_ip, Segment(port, "SYN", CLIENT_SEQ))
    events = (Event("syn", f"{client_name} asks {dest_ip} for a connection to port {port}", client_name,
                    src=client_name, dst=server.name if server else None, ip=dest_ip),)

    def fail(net: Network, reason: str, text: str) -> Result:
        net = net.with_timeout(client_name).with_refusal(client_name, reason).with_try(
            client_name, dest_ip, port, reason)
        return net, (*events, Event("connect_failed", f"{client_name} could not connect to {dest_ip}: {text}",
                                    client_name, (Step(f"{client_name} got a SYN/ACK", False),),
                                    src=client_name, dst=server.name if server else None, ip=dest_ip))

    if server is None:
        return fail(net, NO_HOST, "no answer")
    if not listening(server, port):
        net = carry(net, server.name, server.ip, client.ip, Segment(port, "RST", 0, CLIENT_SEQ + 1))
        return fail(net, CLOSED, f"nothing listens on port {port}")
    net, entry, event = receive_syn(net, server, client.ip, port, CLIENT_SEQ)
    events += (event,)
    if entry is None:
        return fail(net, QUEUE_FULL, "no answer")
    net = carry(net, client_name, client.ip, dest_ip, Segment(port, "ACK", entry.client_next, entry.server_seq + 1))
    net, _ = receive_ack(net, net.host(server.name), client.ip, port, entry.server_seq + 1)
    net = net.with_try(client_name, dest_ip, port)
    trace = (Step(f"{server.name} was waiting for {client.ip}", True),
             Step("the ACK has the number the server sent, plus one", True), Step("decision", "OPEN"))
    return net, (*events, Event("connected", f"{client_name} is connected to {server.name} on port {port}",
                                server.name, trace, src=client_name, dst=server.name, ip=dest_ip, port=port))


def random_sources(net: Network, count: int) -> tuple[str, ...]:
    """``count`` different made-up addresses. The same history gives the same ones, but no two
    floods share theirs: the packets sent so far count too."""
    rng = random.Random(f"{net.seed}/{len(net.frames)}")
    return tuple(str(RANDOM_NETWORK[n]) for n in rng.sample(range(1, RANDOM_NETWORK.num_addresses - 1), count))


def listening(server: Optional[Host], port: int) -> bool:
    """True if there is a host and it takes connections on ``port``."""
    return server is not None and server.tcp is not None and port in server.tcp.ports


def send_syn(net: Network, sender_name: str, dest_ip: str, port: int,
             source_ip: Optional[str] = None, count: int = 1) -> Result:
    """Send ``count`` SYNs and answer nothing. One event sums them up, however many there are."""
    sender, server = require_host(net, sender_name), net.host_by_ip(dest_ip)
    if source_ip == RANDOM_SOURCE:
        sources = random_sources(net, count)
    else:
        sources = (source_ip or sender.ip,) * count
    kept, batch = 0, len(net.frames)  # no other flood starts at the same frame
    for source in sources:
        net = carry(net, sender_name, source, dest_ip, Segment(port, "SYN", CLIENT_SEQ), batch)
        if listening(server, port):
            net, entry, _ = receive_syn(net, net.host(server.name), source, port, CLIENT_SEQ, batch)
            kept += entry is not None
        elif server is not None:
            net = carry(net, server.name, server.ip, source, Segment(port, "RST", 0, CLIENT_SEQ + 1), batch)
    sent = f"{count} SYN{'' if count == 1 else 's'} sent to {dest_ip} port {port}"
    about = {"src": sender_name, "dst": server.name if server else None, "ip": dest_ip, "count": count,
             "kept": kept, "source": None if source_ip == sender.ip else source_ip}
    if server is None:
        return net, (Event("syn_no_host", f"{sent}: no answer", trace=(
            Step(f"a host has the address {dest_ip}", False),), **about),)
    if not listening(server, port):
        return net, (Event("syn_closed", f"{sent}: nothing listens on that port", server.name, (
            Step(f"{server.name} listens on port {port}", False), Step("decision", "RESET")), **about),)
    after = net.host(server.name).tcp
    trace = (Step(f"{server.name} listens on port {port}", True), Step("SYNs it kept a place for", str(kept)),
             Step("SYNs it dropped", str(count - kept)),
             Step("half-open connections now", f"{len(after.half_open)} of {after.queue_size}"))
    if count == 1:
        did = "kept it and waits for the last ACK" if kept else "had no room and dropped it"
    else:
        did = f"kept {kept} and dropped {count - kept}"
    return net, (Event("syn_sent", f"{sent}: the server {did}", server.name, trace, **about),)


def send_ack(net: Network, sender_name: str, dest_ip: str, port: int, ack: int,
             source_ip: Optional[str] = None) -> Result:
    """Send the last ACK of a handshake that was perhaps never seen.

    When the server ignores it, nothing says whether the address or the number was wrong.
    """
    sender, server = require_host(net, sender_name), net.host_by_ip(dest_ip)
    source = source_ip or sender.ip
    net = carry(net, sender_name, source, dest_ip, Segment(port, "ACK", CLIENT_SEQ + 1, ack))
    about = {"src": sender_name, "dst": server.name if server else None, "ip": dest_ip}
    sent = f"ACK sent to {dest_ip} port {port}"
    if server is None:
        return net, (Event("ack_no_host", f"{sent}: no answer", trace=(
            Step(f"a host has the address {dest_ip}", False),), **about),)
    opened = False
    if server.tcp is not None:
        net, opened = receive_ack(net, server, source, port, ack)
    trace = (Step(f"{server.name} was waiting for that address and expected that number", opened),
             Step("decision", "OPEN" if opened else "IGNORE"))
    if opened:
        return net, (Event("ack_opened", f"{sent}: the server opened a connection with {source}",
                           server.name, trace, **about),)
    text = (f"{sent}: the server ignored it. It was not waiting for that address "
            "or did not expect that number.")
    return net, (Event("ack_ignored", text, server.name, trace, **about),)


def tick(net: Network) -> Result:
    """Let one tick pass: half-open connections get older, and a server gives up on the oldest.

    Only on a network with a host that speaks TCP. On any other, nothing changes, not even the clock.
    """
    speakers = [h for h in net.hosts.values() if h.tcp is not None]
    if not speakers:
        return net, ()
    net, events = replace(net, clock=net.clock + 1), []
    for host in speakers:
        older = tuple(replace(e, age=e.age + 1) for e in host.tcp.half_open)
        kept = tuple(e for e in older if e.age < host.tcp.lifetime)
        net = net.with_host(replace(host, tcp=replace(host.tcp, half_open=kept)))
        gone = len(older) - len(kept)
        if gone:
            text = f"{host.name} gives up on {gone} half-open connection{'' if gone == 1 else 's'}"
            events.append(Event("expired", text, host.name,
                                (Step("ticks it waits for the last ACK", str(host.tcp.lifetime)),), count=gone))
    return net, tuple(events)
