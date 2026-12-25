"""TCP: how a server opens a connection, and what it keeps while it waits.

A server that answers a SYN keeps a record of it, a half-open connection, until the last
part of the handshake arrives or it gives up. It has room for a few of them only.

What is simplified:

- Commands name no source port, so a connection is known by the client's address and the
  server's port. Several half-open ones from one address stand for different source ports.
- Time moves in ticks, one for each ``wait``. A handshake that works takes no time.
- A server without room drops the SYN, and the client fails at once instead of trying again.
- Hosts on the internet reach each other directly. TCP on the local network, where ARP
  decides where a packet goes, is not modelled yet.

An event never mentions a sequence number: everybody is told about events. The numbers are in
the frames, which are only shown to a host that saw them.
"""

from __future__ import annotations

from dataclasses import replace
from typing import Optional

from playground.engine.events import Event, Step
from playground.engine.protocols.arp import require_host
from playground.engine.state import Connection, Frame, HalfOpen, Host, Network, Segment

TCP = "TCP"
CLIENT_SEQ = 1000  # every client starts here

# Why a connection was refused (``Network.refused``).
QUEUE_FULL = "queue"
CLOSED = "closed"
NO_HOST = "no_host"

Result = tuple[Network, tuple[Event, ...]]


def describe(s: Segment) -> str:
    """A segment as one line: "SYN port 80 seq 1000"."""
    ack = "" if s.ack is None else f" ack {s.ack}"
    return f"{s.flags} port {s.port} seq {s.seq}{ack}" + (f" {s.data!r}" if s.data else "")


def carry(net: Network, sender_name: str, source_ip: str, dest_ip: str, segment: Segment) -> Network:
    """Put a segment on the wire. ``source_ip`` is who it says it is from.

    The sender's card sees it, and so does the host at ``dest_ip``. Nobody else does.
    """
    sender, dest = require_host(net, sender_name), net.host_by_ip(dest_ip)
    if sender.on_lan or (dest is not None and dest.on_lan):
        raise ValueError("TCP on the local network is not modelled yet")
    seen = frozenset({sender_name} | ({dest.name} if dest else set()))
    return net.with_frame(Frame(source_ip, dest_ip, TCP, describe(segment), seen, segment=segment))


def receive_syn(net: Network, server: Host, source_ip: str, port: int, seq: int) -> tuple[Network, Optional[HalfOpen], Event]:
    """Have a listening ``server`` take a SYN: keep a half-open connection, or drop it if full.

    It answers ``source_ip``, whoever really sent the SYN.
    """
    stack = server.tcp
    used, room = len(stack.half_open), len(stack.half_open) < stack.queue_size
    trace = (Step(f"{server.name} listens on port {port}", True),
             Step("half-open connections", f"{used} of {stack.queue_size}"),
             Step("there is room for another", room))
    about = {"host": server.name, "ip": source_ip}
    if not room:
        text = f"{server.name} has no room for another half-open connection: SYN from {source_ip} dropped"
        return net, None, Event("syn_dropped", text, trace=(*trace, Step("decision", "DROP")), **about)
    entry = HalfOpen(source_ip, port, client_next=seq + 1, server_seq=stack.next_isn)
    net = net.with_host(replace(server, tcp=replace(
        stack, half_open=(*stack.half_open, entry), next_isn=stack.next_isn + stack.isn_step)))
    net = carry(net, server.name, server.ip, source_ip, Segment(port, "SYN/ACK", entry.server_seq, entry.client_next))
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
        net = net.with_timeout(client_name).with_refusal(client_name, reason)
        return net, (*events, Event("connect_failed", f"{client_name} could not connect to {dest_ip}: {text}",
                                    client_name, (Step(f"{client_name} got a SYN/ACK", False),),
                                    src=client_name, dst=server.name if server else None, ip=dest_ip))

    if server is None:
        return fail(net, NO_HOST, "no answer")
    if server.tcp is None or port not in server.tcp.ports:
        net = carry(net, server.name, server.ip, client.ip, Segment(port, "RST", 0, CLIENT_SEQ + 1))
        return fail(net, CLOSED, f"nothing listens on port {port}")
    net, entry, event = receive_syn(net, server, client.ip, port, CLIENT_SEQ)
    events += (event,)
    if entry is None:
        return fail(net, QUEUE_FULL, "no answer")
    net = carry(net, client_name, client.ip, dest_ip, Segment(port, "ACK", entry.client_next, entry.server_seq + 1))
    net, _ = receive_ack(net, net.host(server.name), client.ip, port, entry.server_seq + 1)
    trace = (Step(f"{server.name} was waiting for {client.ip}", True),
             Step("the ACK has the number the server sent, plus one", True), Step("decision", "OPEN"))
    return net, (*events, Event("connected", f"{client_name} is connected to {server.name} on port {port}",
                                server.name, trace, src=client_name, dst=server.name, ip=dest_ip))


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
                                (Step("ticks it waits for the last ACK", str(host.tcp.lifetime)),)))
    return net, tuple(events)
